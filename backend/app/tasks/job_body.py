from __future__ import annotations

import asyncio
import json
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import uuid4

from sqlalchemy import update

from app.core.config import settings
from app.core.db import SessionLocal, begin_immediate, maintenance_session, set_rls_context
from app.core.generation_stop import bind, is_stopped, reset
from app.models.models import Message, TaskRun, TaskStep, ToolCall
from app.services import task_run

from app.tasks.facade import facade_get


def _g(name: str):
    return facade_get(globals(), "app.tasks.job", name)

_executor: Callable | None = None
_CALENDAR_READS = frozenset(
    {
        "list",
        "suggest",
        "prep",
        "followup",
        "calendar.list",
        "calendar.suggest",
        "calendar.prep",
        "calendar.followup",
    }
)


def set_executor(executor: Callable | None) -> None:
    global _executor
    _executor = executor


def commit_job_output(
    db,
    *,
    user_id: int,
    session_id: int,
    generation: int,
    message_id: int | None,
    content: str,
    now: datetime,
    previous_commit_at: datetime | None,
    newer: bool,
    call_ended: bool,
    exec_token: str,
    exec_epoch: int,
    intent_version: int,
) -> tuple[int | None, datetime | None] | None:
    due = task_run.output_commit_due(
        have_output=bool(content),
        newer=newer,
        previous_commit_at=previous_commit_at,
        now=now,
        call_ended=call_ended,
    )
    if not due:
        return message_id, previous_commit_at
    begin_immediate(db)
    held = db.execute(
        update(TaskRun)
        .where(TaskRun.user_id == int(user_id))
        .where(TaskRun.generation == int(generation))
        .where(TaskRun.kind == "job")
        .where(TaskRun.status == "running")
        .where(TaskRun.exec_token == exec_token)
        .where(TaskRun.exec_epoch == int(exec_epoch))
        .where(TaskRun.intent_version == int(intent_version))
        .values(exec_token=exec_token)
    )
    if int(held.rowcount or 0) != 1:
        db.rollback()
        return None
    if message_id is None:
        row = Message(
            session_id=int(session_id),
            role="assistant",
            content=content,
            reasoning=None,
            citations="",
            schedule_card="",
            artifact="",
        )
        db.add(row)
        db.flush()
        message_id = int(row.id)
    else:
        row = db.get(Message, message_id)
        row.content = content
    task_run.touch_progress(
        db,
        user_id=int(user_id),
        generation=int(generation),
        now=now,
    )
    from app.services.resume import publish_event

    publish_event(
        db,
        user_id=int(user_id),
        session_id=int(session_id),
        kind="message",
        body=content or "",
    )
    db.commit()
    return message_id, now


def _loop_enabled() -> bool:
    return _executor is not None or bool(settings.llm_api_key)


def _start(
    db,
    *,
    user_id: int,
    session_id: int,
    generation: int,
    goal: str,
    exec_token: str,
    exec_epoch: int,
    intent_version: int,
) -> tuple[int | None, datetime | None] | None:
    text = (goal or "").strip()
    return _g("commit_job_output")(
        db,
        user_id=int(user_id),
        session_id=int(session_id),
        generation=int(generation),
        message_id=None,
        content=f"已开始：{text}" if text else "已开始。",
        now=datetime.now(timezone.utc),
        previous_commit_at=None,
        newer=True,
        call_ended=True,
        exec_token=exec_token,
        exec_epoch=exec_epoch,
        intent_version=intent_version,
    )


def execute_job(
    task_run_id: int,
    dispatch_token: str,
    dispatch_epoch: int,
    intent_version: int,
) -> None:
    user_id = _task_user_id(int(task_run_id))
    if user_id is None:
        return
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        from app.services.resume import adopt

        pre = db.get(TaskRun, int(task_run_id))
        if pre is None or pre.kind != "job":
            db.rollback()
            return
        worker = uuid4().hex
        begin_immediate(db)
        taken = adopt(
            db,
            task_run_id=int(task_run_id),
            token=str(dispatch_token),
            epoch=int(dispatch_epoch),
            intent_version=int(intent_version),
            worker=worker,
        )
        if taken != 1:
            db.rollback()
            return
        prior_epoch = int(pre.exec_epoch or 0)
        db.refresh(pre)
        held_token = str(pre.exec_token or "")
        held_epoch = int(pre.exec_epoch or 0)
        held_intent = int(pre.intent_version or 1)
        if held_token != worker or held_epoch <= prior_epoch:
            db.rollback()
            return
        goal = pre.goal or ""
        session_id = int(pre.session_id)
        generation = int(pre.generation)
        task_id = int(pre.id)
        last_progress_at = pre.last_progress_at
        db.commit()
        token = bind(user_id=int(user_id), generation=generation)
        try:
            if _latest_step(db, task_id) is None and last_progress_at is None:
                started = _start(
                    db,
                    user_id=int(user_id),
                    session_id=session_id,
                    generation=generation,
                    goal=goal,
                    exec_token=held_token,
                    exec_epoch=held_epoch,
                    intent_version=held_intent,
                )
                if started is None:
                    return
            if not _g("_loop_enabled")():
                _g("_after_drain")(db, user_id=int(user_id), session_id=session_id, task_id=task_id)
                return
            while True:
                _drive(
                    db,
                    user_id=int(user_id),
                    task_id=task_id,
                    worker=held_token,
                    exec_epoch=held_epoch,
                    intent_version=held_intent,
                )
                again = _g("_take_doorbell")(db, session_id)
                if not again:
                    break
                db.refresh(pre)
                if str(pre.exec_token or "") != held_token or int(pre.exec_epoch or 0) != held_epoch:
                    from app.services.resume import dispatch_task

                    dispatch_task(db, task_id)
                    break
            _g("_after_drain")(db, user_id=int(user_id), session_id=session_id, task_id=task_id)
        finally:
            reset(token)
    finally:
        db.close()


def _task_user_id(task_run_id: int) -> int | None:
    db = maintenance_session()
    try:
        row = db.get(TaskRun, int(task_run_id))
        if row is None or row.user_id is None:
            return None
        return int(row.user_id)
    finally:
        db.close()


def _latest_step(db, task_id: int):
    return (
        db.query(TaskStep)
        .filter(TaskStep.task_run_id == int(task_id))
        .order_by(TaskStep.seq.desc())
        .first()
    )


class _HoldPulse:
    def __init__(self, hold) -> None:
        self._hold = hold
        self._stop = threading.Event()
        self._lost = threading.Event()
        self._thread = threading.Thread(target=self._run, name="hold-pulse", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=1)

    def lost(self) -> bool:
        return self._lost.is_set()

    def _run(self) -> None:
        interval = float(settings.llm_timeout) / 2
        while not self._stop.wait(interval):
            db = SessionLocal()
            try:
                set_rls_context(db, int(self._hold.user_id))
                taken = task_run.renew_hold(
                    db,
                    user_id=int(self._hold.user_id),
                    generation=int(self._hold.generation),
                    exec_token=str(self._hold.exec_token),
                    exec_epoch=int(self._hold.exec_epoch),
                    intent_version=int(self._hold.intent_version),
                )
            except Exception:
                db.rollback()
                continue
            finally:
                db.close()
            if taken != 1:
                self._lost.set()
                return


def _drive(
    db,
    *,
    user_id: int,
    task_id: int,
    worker: str,
    exec_epoch: int,
    intent_version: int,
) -> None:
    from app.services.delivery_bind import reset_delivery
    from app.services.loop_round import Hold

    if settings.celery_task_always_eager:
        reset_delivery()
    job = db.get(TaskRun, task_id)
    db.refresh(job)
    if str(job.exec_token or "") != worker or int(job.exec_epoch or 0) != int(exec_epoch):
        return
    if int(job.intent_version or 1) != int(intent_version):
        return
    if _leave_before_model(job):
        return
    hold = Hold(
        user_id=int(user_id),
        generation=int(job.generation),
        exec_token=worker,
        exec_epoch=int(exec_epoch),
        intent_version=int(intent_version),
    )
    pulse = _HoldPulse(hold)
    pulse.start()
    try:
        _drive_held(db, job, hold, pulse)
    finally:
        pulse.stop()


def _drive_held(db, job: TaskRun, hold, pulse: "_HoldPulse") -> None:
    from app.services.loop_round import Phase, save_turn

    while True:
        if is_stopped() or pulse.lost():
            return
        if _renew(db, hold) != 1:
            return
        db.refresh(job)
        if _leave_before_model(job):
            return
        step = _latest_step(db, job.id)
        if step is not None and step.phase == Phase.FINAL_ANSWER.value:
            if _inbox_keeps_going(db, job):
                asked = int(step.seq)
                produced, message_id = _g("_request")(db, job, hold, pulse)
                if produced is None:
                    return
                _consume_inbox(db, job)
                if is_stopped():
                    from app.agents.repetition_guard import REPETITION_LOOP_INTERRUPTED

                    if produced.content == REPETITION_LOOP_INTERRUPTED:
                        save_turn(db, hold=hold, turn=produced, message_id=message_id)
                    return
                saved = save_turn(db, hold=hold, turn=produced, message_id=message_id)
                if saved is None:
                    return
                continue
            _complete_saved_answer(db, hold)
            return
        if step is None or step.phase == Phase.RESULTS_READY.value:
            db.refresh(job)
            if int(job.intent_version or 1) != int(hold.intent_version):
                if not _execution_open(db, int(job.id)):
                    _yield_stale_intent(db, hold)
                return
            asked = None if step is None else int(step.seq)
            produced, message_id = _g("_request")(db, job, hold, pulse)
            if produced is None:
                return
            _consume_inbox(db, job)
            if is_stopped():
                from app.agents.repetition_guard import REPETITION_LOOP_INTERRUPTED

                if produced.content == REPETITION_LOOP_INTERRUPTED:
                    save_turn(db, hold=hold, turn=produced, message_id=message_id)
                return
            saved = save_turn(db, hold=hold, turn=produced, message_id=message_id)
            if saved is None:
                return
            if saved.phase is Phase.FINAL_ANSWER:
                continue
            if asked is not None and saved.seq == asked:
                return
            if saved.seq > int(settings.job_max_steps):
                from app.core.llm import ModelTurn

                save_turn(
                    db,
                    hold=hold,
                    turn=ModelTurn(_BUDGET_FALLBACK, "", (), "stop"),
                    message_id=message_id,
                )
                return
            continue
        drafts: dict[str, dict] = {}
        while True:
            action = _one_pass(db, hold, step.seq, job, drafts, pulse)
            if action == "again":
                continue
            if action == "model":
                break
            return


def _inbox_keeps_going(db, job: TaskRun) -> bool:
    from app.services.loop_round import Phase
    from app.services.session_inbox import (
        REACH_INPUT,
        has_open_delivery,
        is_consumer,
        pending_rows,
        plan,
    )

    if not is_consumer(db, job):
        return False
    step = _latest_step(db, job.id)
    reach = REACH_INPUT if step is not None and step.phase == Phase.FINAL_ANSWER.value else "steer"
    if step is None or (step is not None and step.phase != Phase.FINAL_ANSWER.value):
        return has_open_delivery(db, int(job.session_id), kind="steer")
    if has_open_delivery(db, int(job.session_id), kind="steer"):
        return True
    return plan(pending_rows(db, int(job.session_id)), reach).tag == "Promote"


def _promote_inbox(db, job: TaskRun) -> None:
    from app.services.loop_round import Phase
    from app.services.session_inbox import REACH_INPUT, REACH_STEER, is_consumer, promote

    if not is_consumer(db, job):
        return
    step = _latest_step(db, job.id)
    reach = REACH_INPUT if step is not None and step.phase == Phase.FINAL_ANSWER.value else REACH_STEER
    promote(
        db,
        user_id=int(job.user_id),
        session_id=int(job.session_id),
        reach=reach,
        job=job,
    )
    db.commit()


def _consume_inbox(db, job: TaskRun) -> None:
    from app.services.session_inbox import consume_promoted, is_consumer

    db.refresh(job)
    if not is_consumer(db, job):
        return
    consume_promoted(db, int(job.session_id))
    db.commit()


def _take_doorbell(db, session_id: int) -> bool:
    from app.core.db import begin_immediate
    from app.services.session_doorbell import take

    begin_immediate(db)
    taken = take(db, int(session_id))
    db.commit()
    return taken


def _after_drain(db, *, user_id: int, session_id: int, task_id: int) -> None:
    from app.core.db import begin_immediate
    from app.services.resume import dispatch_task, ring_session
    from app.services.session_doorbell import peek, release_if_quiet
    from app.services.session_inbox import has_pending, max_open_job

    job = db.get(TaskRun, int(task_id))
    if job is not None:
        db.refresh(job)
    top = max_open_job(db, user_id=int(user_id), session_id=int(session_id))
    if (
        job is not None
        and job.status in {"completed", "stopped"}
        and has_pending(db, int(session_id))
        and top is not None
        and int(top.id) != int(job.id)
    ):
        begin_immediate(db)
        ring_session(db, int(session_id))
        db.commit()
        dispatch_task(db, int(top.id))
        return
    begin_immediate(db)
    ringing = peek(db, int(session_id))
    if not ringing:
        release_if_quiet(db, int(session_id))
    db.commit()
    if ringing:
        if top is not None:
            dispatch_task(db, int(top.id))


def _leave_before_model(job: TaskRun) -> bool:
    if job.status in {"stopped", "completed"}:
        return True
    return job.status == "waiting_person" and not bool(job.continuation_due)


def _complete_saved_answer(db, hold) -> None:
    from sqlalchemy import update

    from app.services.loop_round import _leave

    begin_immediate(db)
    matched = db.execute(
        update(TaskRun)
        .where(TaskRun.user_id == hold.user_id)
        .where(TaskRun.generation == hold.generation)
        .where(TaskRun.status == "running")
        .where(TaskRun.exec_token == hold.exec_token)
        .where(TaskRun.exec_epoch == hold.exec_epoch)
        .where(TaskRun.intent_version == hold.intent_version)
        .values(continuation_due=False)
    )
    if int(matched.rowcount or 0) != 1 or _leave(db, hold, status="completed") != 1:
        db.rollback()
        return
    db.commit()


def _execution_open(db, task_run_id: int) -> bool:
    return (
        db.query(ToolCall)
        .join(TaskStep, ToolCall.task_step_id == TaskStep.id)
        .filter(TaskStep.task_run_id == int(task_run_id), ToolCall.state.in_(("pending", "running")))
        .first()
        is not None
    )


def _yield_stale_intent(db, hold) -> None:
    from sqlalchemy import update

    matched = db.execute(
        update(TaskRun)
        .where(TaskRun.user_id == hold.user_id)
        .where(TaskRun.generation == hold.generation)
        .where(TaskRun.status == "running")
        .where(TaskRun.exec_token == hold.exec_token)
        .where(TaskRun.exec_epoch == hold.exec_epoch)
        .values(
            exec_token=None,
            hold_until=None,
            dispatch_token=None,
            dispatch_until=None,
            continuation_due=True,
            exec_epoch=TaskRun.exec_epoch + 1,
        )
    )
    if int(matched.rowcount or 0) != 1:
        db.rollback()
        return
    db.commit()


def _renew(db, hold) -> int:
    return task_run.renew_hold(
        db,
        user_id=hold.user_id,
        generation=hold.generation,
        exec_token=hold.exec_token,
        exec_epoch=hold.exec_epoch,
        intent_version=hold.intent_version,
    )


def _request(db, job: TaskRun, hold, pulse: "_HoldPulse"):
    from app.agents.harness.constitution import load_constitution
    from app.core.llm import _build_job_request, assert_body_within_limit, resolve_executor
    from app.services.loop_round import job_tools
    from app.services.task_images import load_image_blocks
    from app.storage.factory import get_blob_store

    db.refresh(job)
    _promote_inbox(db, job)
    loaded = load_image_blocks(
        db,
        user_id=int(job.user_id),
        task_run_id=int(job.id),
        store=get_blob_store(),
    )
    messages = _transcript(db, job, loaded.blocks if loaded.kind != "hidden" else ())
    tools = job_tools(constitution=load_constitution(), web_constraint=job.web_constraint or "allow")
    messages, tools = _budget_request(db, job, messages, tools)
    assert_body_within_limit(_build_job_request(resolve_executor(), messages, stream=False, tools=tools))
    db.commit()
    if pulse.lost():
        return None, None
    if _executor is not None:
        return _executor(messages, tools), None
    streamed = asyncio.run(_stream_turn(db, job, messages, tools, hold, pulse))
    if streamed is None:
        return None, None
    return streamed


_WRAP_UP_SOON = "步数即将用尽。先给出目前能确定的结论，不要再开新的写入。"
_WRAP_UP_FINAL = (
    "本轮工具步数已用尽。只根据已有对话和工具结果给出最终答复。"
    "不要再调用工具。未完成的部分要说明还剩什么。"
)
_BUDGET_FALLBACK = "步数已用尽，先停在这里。上面是目前能确定的结果。"


def _budget_request(db, job: TaskRun, messages: list[dict], tools: list[dict]) -> tuple[list[dict], list[dict]]:
    from app.services.loop_round import _next_seq

    nxt = _next_seq(db, job.id)
    limit = int(settings.job_max_steps)
    if nxt == limit - 1:
        return [*messages, {"role": "user", "content": _WRAP_UP_SOON}], tools
    if nxt >= limit:
        return [*messages, {"role": "user", "content": _WRAP_UP_FINAL}], []
    return messages, tools


def _transcript(db, job: TaskRun, blocks) -> list[dict]:
    from app.services.loop_round import Phase, model_tool_name, stored_reasoning

    goal = job.goal or ""
    if blocks:
        content: str | list = [{"type": "text", "text": goal}, *list(blocks)]
    else:
        content = goal
    messages: list[dict] = [{"role": "user", "content": content}]
    steps = (
        db.query(TaskStep)
        .filter(TaskStep.task_run_id == job.id)
        .order_by(TaskStep.seq.asc())
        .all()
    )
    from app.services.session_inbox import delivered_rows, is_consumer

    by_seq: dict[int, list[str]] = {}
    consumer = is_consumer(db, job)
    if consumer:
        for item in delivered_rows(db, int(job.session_id)):
            by_seq.setdefault(int(item.after_seq), []).append(item.text)
        for text in by_seq.get(0, []):
            messages.append({"role": "user", "content": text})
    for step in steps:
        if step.phase == Phase.RESULTS_READY.value:
            calls = (
                db.query(ToolCall)
                .filter(ToolCall.task_step_id == step.id)
                .order_by(ToolCall.position.asc())
                .all()
            )
            from app.core.llm import assistant_tool_message

            messages.append(
                assistant_tool_message(
                    content=step.content or "",
                    reasoning=stored_reasoning(step),
                    calls=[
                        {
                            "id": call.tool_call_id,
                            "type": "function",
                            "function": {"name": model_tool_name(call.name), "arguments": call.arguments or "{}"},
                        }
                        for call in calls
                    ],
                )
            )
            for call in calls:
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.tool_call_id,
                        "content": call.result or "",
                    }
                )
        elif consumer and step.phase == Phase.FINAL_ANSWER.value and (step.content or ""):
            messages.append({"role": "assistant", "content": step.content})
        if consumer:
            for text in by_seq.get(int(step.seq), []):
                messages.append({"role": "user", "content": text})
    return messages


async def _stream_turn(db, job: TaskRun, messages: list[dict], tools: list[dict], hold, pulse: "_HoldPulse"):
    from app.core.llm import (
        AnswerDelta,
        ModelTurn,
        ReasoningDelta,
        Role,
        ToolCallDelta,
        ToolCallSpec,
        ToolRoundEnd,
        stream_chat,
    )

    from app.agents.repetition_guard import (
        REPETITION_LOOP_INTERRUPTED,
        REPETITION_LOOP_INTERRUPTED_USER,
        STOP_PATH_MIN_CHARS,
        RunawayStreamWatch,
        is_runaway_repetition,
    )

    content: list[str] = []
    reasoning: list[str] = []
    fragments: dict[int, dict[str, str]] = {}
    finish = "stop"
    message_id = None
    previous = None
    visible_watch = RunawayStreamWatch()
    reasoning_watch = RunawayStreamWatch()
    runaway = False

    async for item in stream_chat(messages, role=Role.CHAT, tools=tools, job=True):
        if pulse.lost():
            return None
        if isinstance(item, ReasoningDelta):
            if reasoning_watch.feed(item.text):
                runaway = True
                break
            reasoning.append(item.text)
            continue
        if isinstance(item, AnswerDelta):
            if visible_watch.feed(item.text):
                runaway = True
                break
            content.append(item.text)
            stored = _g("commit_job_output")(
                db,
                user_id=int(job.user_id),
                session_id=int(job.session_id),
                generation=int(job.generation),
                message_id=message_id,
                content="".join(content),
                now=datetime.now(timezone.utc),
                previous_commit_at=previous,
                newer=True,
                call_ended=False,
                exec_token=hold.exec_token,
                exec_epoch=hold.exec_epoch,
                intent_version=hold.intent_version,
            )
            if stored is None:
                return None
            message_id, previous = stored
            continue
        if isinstance(item, ToolCallDelta):
            slot = fragments.setdefault(item.index, {"id": "", "name": "", "arguments": ""})
            if item.id:
                slot["id"] = item.id
            if item.name:
                slot["name"] = item.name
            slot["arguments"] += item.arguments
            continue
        if isinstance(item, ToolRoundEnd):
            finish = item.finish
    if pulse.lost():
        return None
    visible = "".join(content).strip()
    thought = "".join(reasoning)
    stopped = is_stopped()
    if runaway or (
        finish == "stop" and len(visible) >= STOP_PATH_MIN_CHARS and is_runaway_repetition(visible)
    ) or (stopped and visible and is_runaway_repetition(visible)):
        visible = REPETITION_LOOP_INTERRUPTED
        thought = ""
        fragments = {}
        finish = "stop"
        content = [REPETITION_LOOP_INTERRUPTED_USER]
    if content:
        stored = _g("commit_job_output")(
            db,
            user_id=int(job.user_id),
            session_id=int(job.session_id),
            generation=int(job.generation),
            message_id=message_id,
            content="".join(content) if visible != REPETITION_LOOP_INTERRUPTED else REPETITION_LOOP_INTERRUPTED_USER,
            now=datetime.now(timezone.utc),
            previous_commit_at=previous,
            newer=True,
            call_ended=True,
            exec_token=hold.exec_token,
            exec_epoch=hold.exec_epoch,
            intent_version=hold.intent_version,
        )
        if stored is None:
            return None
        message_id, _previous = stored
    specs = tuple(
        ToolCallSpec(slot["id"], slot["name"], slot["arguments"])
        for _index, slot in sorted(fragments.items())
    )
    return ModelTurn(visible, thought, specs, finish), message_id


def _remote_marker(db, row: ToolCall) -> str:
    token = (row.claim_token or "").strip()
    if not token:
        return ""
    from app.models.models import ScheduleConfirmClaim

    claim = db.get(ScheduleConfirmClaim, token)
    if claim is None:
        return ""
    return (claim.remote_request_id or "").strip()


def _lookup_armed(db, hold, row: ToolCall) -> str:
    before = row.state
    from app.services.loop_round import note_unknown

    note_unknown(db, hold=hold, tool_call_id=row.tool_call_id)
    fresh = db.get(ToolCall, row.id)
    if fresh is None or fresh.state == before:
        return "leave"
    step = db.get(TaskStep, fresh.task_step_id)
    if step is not None and step.phase == "results_ready":
        return "model"
    return "again"


def _one_pass(db, hold, seq: int, job: TaskRun, drafts: dict[str, dict], pulse: "_HoldPulse") -> str:
    from app.services.loop_round import TERMINAL, CallState, Phase, begin_read, claim_call, observe_ready, open_cards, save_read_result

    begin_immediate(db)
    step = (
        db.query(TaskStep)
        .filter(TaskStep.task_run_id == job.id, TaskStep.seq == seq)
        .one()
    )
    rows = (
        db.query(ToolCall)
        .filter(ToolCall.task_step_id == step.id)
        .order_by(ToolCall.position.asc())
        .all()
    )
    for row in rows:
        if CallState(row.state) in TERMINAL:
            continue
        if row.state == CallState.AWAITING_DESKTOP.value:
            from app.services.desktop_work import settle_readonly

            outcome = settle_readonly(db, hold, row)
            if outcome is not None:
                return outcome
            continue
        if _remote_marker(db, row):
            from app.agents.tools.registry import is_package_tool

            if is_package_tool(row.name):
                from app.services.loop_round import lookup_desktop_write

                return lookup_desktop_write(db, hold=hold, tool_call_id=row.tool_call_id)
            return _lookup_armed(db, hold, row)
        arguments = _load(row.arguments)
        from app.agents.tools.registry import dispatch_refusal

        refusal = dispatch_refusal(row.name, arguments)
        if refusal is not None:
            from app.services.loop_round import record_dispatch_result

            outcome = record_dispatch_result(db, hold=hold, tool_call_id=row.tool_call_id, result=refusal)
            if outcome == "stale":
                return "leave"
            return outcome
        rejection = _reject_uninvoked(db, row, int(job.user_id))
        if rejection is not None:
            return _stored(db, hold, row.tool_call_id, rejection, rejected=True)
        if claim_call(row.name, arguments):
            continue
        if row.state == CallState.PENDING.value and _readonly_desktop(row.name, arguments):
            from app.services.desktop_work import park_readonly

            return park_readonly(db, hold, row, arguments)
        if row.state == CallState.RUNNING.value and row.tool_call_id in drafts:
            continue
        if row.state not in {CallState.PENDING.value, CallState.RUNNING.value}:
            continue
        if is_stopped() or pulse.lost():
            return "leave"
        if _renew(db, hold) != 1:
            return "leave"
        outcome = begin_read(db, hold=hold, tool_call_id=row.tool_call_id)
        if outcome == "stale":
            return "leave"
        if outcome == "busy":
            continue
        if outcome == "denied":
            fresh = db.get(TaskStep, step.id)
            db.refresh(fresh)
            if fresh.phase == Phase.RESULTS_READY.value:
                return "model"
            return "again"
        from app.services.call_owner import mark_handoff

        if not mark_handoff(db, tool_call_pk=int(row.id)):
            return "leave"
        try:
            result = _invoke(db, job, row)
        except Exception as exc:
            if pulse.lost():
                return "leave"
            return _stored(db, hold, row.tool_call_id, f"{type(exc).__name__}: {exc}", rejected=True)
        card = result.schedule_card if isinstance(result.schedule_card, dict) else None
        if card is not None:
            from app.services.schedule_confirm import schedule_card_needs_claim

            if schedule_card_needs_claim(card):
                drafts[row.tool_call_id] = card
                return "again"
        if result.denied:
            return _stored(db, hold, row.tool_call_id, result.deny_reason or "未执行", rejected=True)
        return _stored(db, hold, row.tool_call_id, _result_text(result), rejected=False)
    pending_claims = [
        row
        for row in rows
        if row.state == CallState.PENDING.value and claim_call(row.name, _load(row.arguments))
    ]
    if pending_claims or drafts:
        if is_stopped():
            return "leave"
        open_cards(db, hold=hold, step_id=step.id, drafts=drafts or None)
        return "leave"
    if any(row.state == CallState.AWAITING_DESKTOP.value for row in rows):
        from app.services.desktop_work import leave_for_desktop

        return leave_for_desktop(db, hold)
    if any(CallState(row.state) not in TERMINAL for row in rows):
        return "leave"
    if observe_ready(db, hold=hold, step_id=step.id):
        return "model"
    return "leave"


def _stored(db, hold, tool_call_id: str, result: str, *, rejected: bool) -> str:
    from app.services.loop_round import save_read_result

    _step, entered = save_read_result(
        db,
        hold=hold,
        tool_call_id=tool_call_id,
        result=result,
        rejected=rejected,
    )
    return "model" if entered else "again"


def _readonly_desktop(name: str, arguments: dict) -> bool:
    from app.agents.tools.registry import get_row, legacy_desktop, needs_confirm

    row = get_row(name)
    return (
        row is not None
        and row.runner == "package"
        and not legacy_desktop(name)
        and not needs_confirm(name, arguments)
    )


def _reject_uninvoked(db, row: ToolCall, user_id: int) -> str | None:
    from app.services.desktop_devices import list_devices
    from app.services.loop_round import claim_call, desktop_device_label

    from app.agents.tools.registry import is_package_tool, legacy_desktop

    if legacy_desktop(row.name):
        if (row.claim_token or "").strip():
            return None
        device_id = _load(row.arguments).get("device_id")
        if type(device_id) is not int or desktop_device_label(db, user_id, device_id) is None:
            return "缺少设备，未打开。"
        return None
    if is_package_tool(row.name):
        if (row.claim_token or "").strip():
            return None
        if not list_devices(db, user_id=user_id):
            return "当前无法执行。"
        return None
    if row.name == "errand.place" and (row.arguments or "").strip() in {"", "{}"}:
        return "订单无效，未执行。"
    if row.name != "calendar":
        return None
    arguments = _load(row.arguments)
    if claim_call(row.name, arguments):
        return None
    action = str(arguments.get("action") or "").strip()
    if action in _CALENDAR_READS:
        return None
    return "未知的日历动作，未执行。"


def _invoke(db, job: TaskRun, row: ToolCall):
    from app.agents.harness.gateway import invoke
    from app.agents.harness.types import ToolContext

    return invoke(
        row.name,
        ToolContext(
            db=db,
            message=job.goal or "",
            history=[],
            user_id=int(job.user_id),
            task_id=int(job.id),
            generation=int(job.generation),
            require_task=True,
        ),
        _load(row.arguments),
    )


def _result_text(result) -> str:
    answer = getattr(result, "direct_answer", None)
    if isinstance(answer, str) and answer.strip():
        return answer
    blocks: list[str] = []
    for item in getattr(result, "evidence", None) or []:
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        if isinstance(url, str) and url:
            title = item.get("title")
            label = title if isinstance(title, str) and title else url
            lines = [f"[{label}]({url})"]
            for key in ("snippet", "summary", "content"):
                text = item.get(key)
                if isinstance(text, str) and text:
                    lines.append(text)
            blocks.append("\n".join(lines))
            continue
        text = item.get("snippet") or item.get("content") or item.get("title") or ""
        if text:
            blocks.append(str(text))
    if blocks:
        return "\n\n".join(blocks)
    card = getattr(result, "schedule_card", None)
    if isinstance(card, dict):
        title = card.get("title") or card.get("mode") or ""
        if title:
            return str(title)
    return ""


def _load(raw: str | None) -> dict:
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
