import asyncio
import json
import logging
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session as DbSession

from app.agents.context import invalidate_summary_if_needed, refresh_session_context
from app.chat_images import ChatImage, ImageRejected, decode_chat_images
from app.core.auth import get_current_user
from app.core.config import settings
from app.core.db import SessionLocal, begin_immediate, set_rls_context
from app.core.deps import get_db_scoped
from app.core.messages import LLM_TIMEOUT_MESSAGE, llm_user_error
from app.core.moderation import INPUT_BLOCKED_MESSAGE, contains_sensitive, redact_text
from app.core.ownership import require_owned_session
from app.core.redis import sliding_window_allow_async
from app.models.models import Message, Session as ChatSession, TaskRun, User
from app.services import task_run
from app.services.memory import remember_from_turn
from app.services.message_format import model_turn
from app.services.session import auto_name, generate_session_title

router = APIRouter(prefix="/api/chat", tags=["chat"])
logger = logging.getLogger(__name__)

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}
_OPEN = ("running", "waiting_person", "waiting_resource")
_SETTLED = ("completed", "stopped", "waiting_person", "waiting_resource")


def _loop_error_text(content: str) -> bool:
    return content == "body_limit" or content == LLM_TIMEOUT_MESSAGE or content.startswith("模型调用失败：")


class ChatImageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    media_type: str
    data_base64: str


class ChatRequest(BaseModel):
    session_id: int
    message: str = ""
    use_kb: bool = False
    document_ids: list[int] = Field(default_factory=list)
    regenerate_message_id: int | None = None
    images: list[ChatImageIn] = Field(default_factory=list)


def _sse(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def _release_request_session(db: DbSession) -> None:
    if db.new or db.dirty or db.deleted:
        db.commit()
    else:
        db.rollback()


def _apply_regenerate(
    db: DbSession,
    req: ChatRequest,
    *,
    user_id: int,
) -> tuple[ChatSession, list[dict], str] | None:
    """Delete target assistant + later turns; return session, history before user turn, user text."""
    try:
        session = require_owned_session(db, req.session_id, user_id)
    except Exception:
        return None

    target = db.get(Message, req.regenerate_message_id)
    if not target or target.session_id != req.session_id or target.role != "assistant":
        return None

    prior_user = (
        db.query(Message)
        .filter(
            Message.session_id == req.session_id,
            Message.id < target.id,
            Message.role == "user",
        )
        .order_by(Message.id.desc())
        .first()
    )
    if not prior_user:
        return None

    user_content = prior_user.content
    from app.services.schedule_confirm import cancel_open_schedule_claims

    cancel_open_schedule_claims(db, req.session_id)
    db.query(Message).filter(
        Message.session_id == req.session_id,
        Message.id >= target.id,
    ).delete(synchronize_session=False)
    db.commit()

    remaining = (
        db.query(Message)
        .filter(Message.session_id == req.session_id)
        .order_by(Message.id)
        .all()
    )
    history = [model_turn(m) for m in remaining]
    if history and history[-1]["role"] == "user":
        history = history[:-1]

    max_remaining_id = remaining[-1].id if remaining else 0
    if invalidate_summary_if_needed(session, max_remaining_id):
        db.commit()

    return session, history, user_content


def _prepare_session_context(
    db: DbSession,
    req: ChatRequest,
    *,
    user_id: int,
    load_kb_flags: bool = True,
    user_message: str | None = None,
    history_override: list[dict] | None = None,
    void_drafts: bool = True,
    skip_message_id: int | None = None,
) -> tuple[ChatSession | None, list[dict], str | None, int, bool, bool, dict | None]:
    """Load session, history, KB flags. Returns session or None."""
    try:
        session = require_owned_session(db, req.session_id, user_id)
    except Exception:
        return None, [], None, user_id, False, False, None

    msg_text = user_message if user_message is not None else req.message

    if history_override is not None:
        history = history_override
    else:
        history = []
        for row in db.query(Message).filter(Message.session_id == req.session_id).order_by(Message.id).all():
            if skip_message_id is not None and row.id == skip_message_id:
                continue
            history.append(model_turn(row))

    new_title: str | None = None
    if (
        not req.regenerate_message_id
        and session.title == "新会话"
        and not any(m["role"] == "user" for m in history)
    ):
        new_title = auto_name(session.id, msg_text)
        session.title = new_title
        db.commit()

    uid = session.user_id or user_id
    if session.pending_calendar:
        session.pending_calendar = ""
        db.commit()
    if void_drafts and history_override is None:
        from app.services.calendar import void_draft_schedule_cards

        void_draft_schedule_cards(db, session.id)

    has_kb_docs = False
    tabular = False
    if load_kb_flags:
        from app.models.models import Document
        from app.services.data_analysis import has_tabular_docs

        ready_q = db.query(Document).filter(Document.user_id == uid, Document.status == "ready")
        if req.document_ids:
            ready_q = ready_q.filter(Document.id.in_(req.document_ids))
        has_kb_docs = ready_q.count() > 0
        tabular = has_tabular_docs(db, user_id=uid, document_ids=req.document_ids or None)

    return session, history, new_title, uid, bool(has_kb_docs), bool(tabular), None


def _replace_session_title(session_id: int, expected: str, title: str, user_id: int) -> bool:
    """Write title on a fresh DB session so SSE teardown cannot roll it back."""
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        row = db.get(ChatSession, session_id)
        if row is None or row.title != expected:
            return False
        row.title = title
        db.commit()
        return True
    except Exception:
        logger.exception("replace session title failed")
        db.rollback()
        return False
    finally:
        db.close()


def _card_event_body(schedule_card: dict) -> str:
    token = str(schedule_card.get("confirm_token") or "").strip()
    if token:
        return token
    for action in schedule_card.get("actions") or []:
        if isinstance(action, dict):
            owned = str(action.get("confirm_token") or "").strip()
            if owned:
                return owned
    return "card"


def _save_assistant_turn(
    db: DbSession,
    session_id: int,
    content: str,
    *,
    reasoning: str | None = None,
    citations_payload: list | None = None,
    schedule_card: dict | None = None,
    artifact_stored: dict | None = None,
    job_generation: int | None = None,
) -> None:
    from app.services.schedule_confirm import phase_for_stored_card

    stored_reasoning = reasoning.strip() if isinstance(reasoning, str) else ""
    if not content and not stored_reasoning:
        return
    begin_immediate(db)
    schedule_card = phase_for_stored_card(db, schedule_card)
    db.add(
        Message(
            session_id=session_id,
            role="assistant",
            content=content or "",
            reasoning=stored_reasoning or None,
            citations=json.dumps(citations_payload or [], ensure_ascii=False) if citations_payload else "",
            schedule_card=json.dumps(schedule_card, ensure_ascii=False) if schedule_card else "",
            artifact=json.dumps(artifact_stored, ensure_ascii=False) if artifact_stored else "",
        )
    )
    owner = db.get(ChatSession, session_id)
    if job_generation is not None and owner is not None and owner.user_id is not None:
        task_run.touch_progress(
            db,
            user_id=int(owner.user_id),
            generation=int(job_generation),
        )
    if schedule_card and owner is not None and owner.user_id is not None:
        from app.services.resume import publish_event

        publish_event(
            db,
            user_id=int(owner.user_id),
            session_id=int(session_id),
            kind="message",
            body=_card_event_body(schedule_card),
        )
    db.commit()


def _commit_user_turn(db: DbSession, session: ChatSession, message: str) -> Message:
    row = Message(session_id=session.id, role="user", content=message)
    db.add(row)
    session.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


def _bind_job_images(
    db: DbSession,
    *,
    user_id: int,
    task_run_id: int | None,
    images: tuple[ChatImage, ...],
) -> None:
    if not images or task_run_id is None:
        return
    from app.services.task_images import bind_images
    from app.storage.factory import get_blob_store

    bind_images(
        db,
        user_id=int(user_id),
        task_run_id=int(task_run_id),
        images=images,
        store=get_blob_store(),
    )


def _remember_turn_isolated(
    user_id: int,
    user_message: str,
    assistant_content: str,
    generation: int | None = None,
    status: str | None = None,
) -> None:
    """Extract memories on a worker thread with a dedicated DB session."""
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        remember_from_turn(
            db,
            user_id=user_id,
            user_message=user_message,
            assistant_message=assistant_content,
            generation=generation,
            status=status,
        )
    except Exception:
        logger.exception("memory extract failed")
    finally:
        db.close()


def _refresh_context_isolated(
    user_id: int,
    session_id: int,
    *,
    citations: list | None = None,
    document_ids: list[int] | None = None,
    analysis_summary: dict | None = None,
    artifact: dict | None = None,
) -> None:
    """Refresh session summary + working_state on a worker thread."""
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        refresh_session_context(
            db,
            session_id=session_id,
            user_id=user_id,
            citations=citations,
            document_ids=document_ids,
            analysis_summary=analysis_summary,
            artifact=artifact,
        )
    except Exception:
        logger.exception("context refresh failed")
    finally:
        db.close()


def _store_document_ids(db: DbSession, session: ChatSession, document_ids: list[int]) -> None:
    if not document_ids:
        return
    from app.agents.context.working_state import dump_working_state, load_working_state, merge_working_state

    session.working_state = dump_working_state(
        merge_working_state(load_working_state(session), document_ids=document_ids)
    )
    db.commit()


def _admit_chat_turn(
    db: DbSession,
    *,
    user_id: int,
    session_id: int,
    message: str,
    message_id: int | None,
    images: tuple[ChatImage, ...],
    document_ids: list[int],
    use_kb: bool,
) -> tuple[int, int, str, str]:
    from app.services.resume import dispatch_task, enqueue_job
    from app.services.session_doorbell import ring
    from app.services.session_inbox import enqueue_steer

    del use_kb
    begin_immediate(db)
    inbox = enqueue_steer(
        db,
        user_id=user_id,
        session_id=session_id,
        text=message,
        message_id=message_id,
    )
    ring(db, session_id)
    db.commit()
    task_id = enqueue_job(
        db,
        user_id=user_id,
        session_id=session_id,
        goal=message,
        web="allow",
        message_id=message_id,
        dispatch=False,
    )
    _bind_job_images(db, user_id=user_id, task_run_id=task_id, images=images)
    if document_ids:
        session = db.get(ChatSession, session_id)
        if session is not None:
            _store_document_ids(db, session, document_ids)
    dispatch_task(db, task_id)
    return task_id, int(inbox.id), str(inbox.kind), str(inbox.receipt)


def _loop_row(db: DbSession, *, user_id: int, session_id: int) -> TaskRun | None:
    return (
        db.query(TaskRun)
        .filter(
            TaskRun.user_id == int(user_id),
            TaskRun.session_id == int(session_id),
            TaskRun.kind == "job",
        )
        .order_by(TaskRun.generation.desc())
        .first()
    )


def _assistant_after(db: DbSession, session_id: int, after_id: int | None) -> Message | None:
    query = db.query(Message).filter(Message.session_id == int(session_id), Message.role == "assistant")
    if after_id is not None:
        query = query.filter(Message.id > int(after_id))
    return query.order_by(Message.id.desc()).first()


def _parse_json_list(raw: str | None) -> list:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def _parse_json_dict(raw: str | None) -> dict | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


@router.post("")
async def chat(
    req: ChatRequest,
    request: Request,
    db: DbSession = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    t0 = time.perf_counter()
    is_regenerate = req.regenerate_message_id is not None
    user_message = req.message
    uid = current_user.id

    try:
        rate_session = require_owned_session(db, req.session_id, uid)
    except Exception:
        _release_request_session(db)
        return StreamingResponse(
            iter([_sse({"type": "error", "content": "会话不存在"})]),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )

    allowed, _, retry_after = await sliding_window_allow_async(
        f"chat:user:{rate_session.user_id or uid}",
        limit=settings.chat_rate_limit,
        window_seconds=settings.chat_rate_window_seconds,
    )
    if not allowed:
        _release_request_session(db)
        return StreamingResponse(
            iter([_sse({"type": "error", "content": "请求过于频繁，请稍后再试"})]),
            status_code=429,
            media_type="text/event-stream",
            headers={**SSE_HEADERS, "Retry-After": str(max(1, retry_after))},
        )

    if is_regenerate and req.images:
        return JSONResponse({"detail": "regenerate"}, status_code=400)

    prior_user_id: int | None = None
    if is_regenerate:
        reg = _apply_regenerate(db, req, user_id=uid)
        if reg is None:
            _release_request_session(db)
            return StreamingResponse(
                iter([_sse({"type": "error", "content": "无法重新生成：消息不存在或格式无效"})]),
                media_type="text/event-stream",
                headers=SSE_HEADERS,
            )
        session, _history, user_message = reg
        prior = (
            db.query(Message)
            .filter(Message.session_id == session.id, Message.role == "user")
            .order_by(Message.id.desc())
            .first()
        )
        prior_user_id = None if prior is None else int(prior.id)
        ctx = _prepare_session_context(
            db,
            req,
            user_id=uid,
            load_kb_flags=False,
            user_message=user_message,
            history_override=_history,
        )
        _, _history, new_title, uid, _, _, _pending = ctx
    else:
        ctx = _prepare_session_context(db, req, user_id=uid, load_kb_flags=False, void_drafts=False)
        session, _history, new_title, uid, _, _, _pending = ctx

    if session is None:
        _release_request_session(db)
        return StreamingResponse(
            iter([_sse({"type": "error", "content": "会话不存在"})]),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )

    if contains_sensitive(user_message):
        return JSONResponse({"detail": INPUT_BLOCKED_MESSAGE}, status_code=400)

    try:
        images: tuple[ChatImage, ...] = decode_chat_images(
            req.images,
            max_upload_mb=settings.max_upload_mb,
        )
    except ImageRejected as exc:
        return JSONResponse({"detail": exc.code}, status_code=400)

    saved_user_id: int | None = prior_user_id
    if not is_regenerate:
        saved_user_id = _commit_user_turn(db, session, user_message).id

    from app.services.calendar import void_draft_schedule_cards

    admit_error: str | None = None
    keep_task_run_id, inbox_id, inbox_kind, inbox_receipt = 0, 0, "steer", "queued"
    try:
        keep_task_run_id, inbox_id, inbox_kind, inbox_receipt = _admit_chat_turn(
            db,
            user_id=uid,
            session_id=session.id,
            message=user_message,
            message_id=saved_user_id,
            images=images,
            document_ids=list(req.document_ids or []),
            use_kb=bool(req.use_kb),
        )
        void_draft_schedule_cards(db, session.id, keep_task_run_id=keep_task_run_id)
    except Exception as exc:
        from app.chat_images import RequestBodyTooLarge

        admit_error = "body_limit" if isinstance(exc, RequestBodyTooLarge) else llm_user_error(exc)
        held = _loop_row(db, user_id=uid, session_id=session.id)
        if held is not None:
            keep_task_run_id = int(held.id)
    _release_request_session(db)

    async def agent_event_gen():
        from app.core.chat_activity import enter_chat_turn, leave_chat_turn
        from app.tasks.job_body import _loop_enabled

        enter_chat_turn()
        seen_text = ""
        seen_reasoning = ""
        seen_citations = ""
        seen_card = ""
        last_status = ""
        ttft_logged = False
        try:
            ack = {
                "type": "ack",
                "path": "agent",
                "keep_task_run_id": keep_task_run_id,
                "inbox_id": inbox_id,
                "kind": inbox_kind,
                "receipt": inbox_receipt,
            }
            yield _sse(ack)
            if admit_error:
                yield _sse({"type": "error", "content": admit_error})
                yield _sse({"type": "done"})
                return
            if new_title:
                yield _sse({"type": "session_title", "content": new_title})
            yield _sse({"type": "status", "phase": "planning"})
            idle_rounds = 0
            while True:
                if await request.is_disconnected():
                    return
                snap = SessionLocal()
                try:
                    set_rls_context(snap, uid)
                    job = _loop_row(snap, user_id=uid, session_id=req.session_id)
                    assistant = _assistant_after(snap, req.session_id, saved_user_id)
                    status = "" if job is None else str(job.status)
                    generation = None if job is None else int(job.generation)
                    content = "" if assistant is None else str(assistant.content or "")
                    reasoning = "" if assistant is None else str(assistant.reasoning or "")
                    citations_raw = "" if assistant is None else str(assistant.citations or "")
                    card_raw = "" if assistant is None else str(assistant.schedule_card or "")
                    snap.rollback()
                finally:
                    snap.close()

                if status and status != last_status:
                    yield _sse({"type": "status", "phase": status})
                    last_status = status
                if reasoning and reasoning != seen_reasoning:
                    delta = reasoning[len(seen_reasoning) :] if reasoning.startswith(seen_reasoning) else reasoning
                    if delta:
                        yield _sse({"type": "reasoning", "content": delta})
                    seen_reasoning = reasoning
                visible = redact_text(content)
                failed = bool(visible) and _loop_error_text(visible)
                if visible and visible != seen_text and not failed:
                    delta = visible[len(seen_text) :] if visible.startswith(seen_text) else visible
                    if delta:
                        if not ttft_logged:
                            ttft_ms = int((time.perf_counter() - t0) * 1000)
                            logger.info("chat_ttft path=session_loop ttft_ms=%d regenerate=%s", ttft_ms, is_regenerate)
                            yield _sse({"type": "ttft", "ms": ttft_ms, "path": "agent"})
                            ttft_logged = True
                        yield _sse({"type": "token", "content": delta})
                    seen_text = visible
                if citations_raw and citations_raw != seen_citations:
                    cites = _parse_json_list(citations_raw)
                    if cites:
                        yield _sse({"type": "citations", "citations": cites})
                    seen_citations = citations_raw
                if card_raw and card_raw != seen_card:
                    card = _parse_json_dict(card_raw)
                    if card:
                        stamped = {**card, "task_kind": "job"}
                        if generation is not None:
                            stamped["task_generation"] = generation
                        yield _sse({"type": "schedule_card", "card": stamped})
                    seen_card = card_raw

                settled = status in _SETTLED or job is None
                if not _loop_enabled() and status == "running":
                    settled = True
                if settled:
                    if failed:
                        yield _sse({"type": "error", "content": visible})
                        yield _sse({"type": "done"})
                        return
                    if status == "completed" and new_title and not is_regenerate:
                        try:
                            llm_title = await asyncio.to_thread(
                                generate_session_title,
                                user_message,
                                seen_text,
                            )
                            if llm_title and llm_title != new_title:
                                replaced = await asyncio.to_thread(
                                    _replace_session_title,
                                    req.session_id,
                                    new_title,
                                    llm_title,
                                    uid,
                                )
                                if replaced:
                                    yield _sse({"type": "session_title", "content": llm_title})
                        except Exception:
                            logger.exception("session title llm failed")
                    yield _sse({"type": "done"})
                    return
                idle_rounds += 1
                if idle_rounds % 8 == 0:
                    yield ": ping\n\n"
                await asyncio.sleep(0.25)
        except Exception as exc:
            yield _sse({"type": "error", "content": llm_user_error(exc)})
            yield _sse({"type": "done"})
        finally:
            leave_chat_turn()

    return StreamingResponse(agent_event_gen(), media_type="text/event-stream", headers=SSE_HEADERS)


class AcknowledgeBody(BaseModel):
    generation: int
    call_id: str
    control: str = ""


@router.post("/acknowledge")
def acknowledge_unknown(
    body: AcknowledgeBody,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db_scoped),
):
    from app.services.call_owner import acknowledge
    from app.services.call_policy import ACK_CONTROL

    set_rls_context(db, int(user.id))
    accepted = acknowledge(
        db,
        user_id=int(user.id),
        generation=int(body.generation),
        call_id=body.call_id,
        submitted_control=body.control == ACK_CONTROL,
    )
    return {"accepted": bool(accepted)}


class StopBody(BaseModel):
    session_id: int


@router.post("/stop")
def stop_session_jobs(
    body: StopBody,
    user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db_scoped),
):
    from app.services.session_doorbell import abandon
    from app.services.session_inbox import withdraw_pending_steers

    set_rls_context(db, int(user.id))
    require_owned_session(db, int(body.session_id), int(user.id))
    listed = task_run.open_jobs(db, user_id=int(user.id), session_id=int(body.session_id))
    stopped = []
    for job in listed:
        try:
            task_run.stop(user_id=int(user.id), generation=int(job.generation))
            stopped.append(int(job.generation))
        except task_run.MissingTurn:
            continue
    begin_immediate(db)
    withdrawn = withdraw_pending_steers(db, user_id=int(user.id), session_id=int(body.session_id))
    abandon(db, int(body.session_id))
    db.commit()
    return {"ok": True, "stopped": stopped, "withdrawn": withdrawn}
