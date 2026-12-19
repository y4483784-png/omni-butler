# Copyright 2026 Omni-Butler
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# Portions of this file are derived from OpenAI Codex
# commit 8aedba0c4f5e0f52abb8e49388d9cc8b1f84ec1e
# file codex-rs/core/src/session/async_compaction.rs
# OpenAI Codex Copyright 2025 OpenAI
"""Incremental session-summary compaction for ContextManager."""

from __future__ import annotations

import logging
import threading
from typing import Any

from sqlalchemy.orm import Session

from app.agents.context.window import recent_turns, to_logical_turns
from app.agents.context.working_state import (
    dump_working_state,
    load_working_state,
    merge_working_state,
)
from app.core.config import settings
from app.core.llm import Role, complete_json
from app.models.models import Message
from app.models.models import Session as ChatSession

logger = logging.getLogger(__name__)

SUMMARY_SYSTEM = """你是办公助手的会话摘要器。只输出 JSON：{"summary":"一段中文摘要"}。
硬性要求：
1. 保留用户目标与约束、已确认事实与关键数字（可带来源文件名）、未完成任务、工具失败原因、涉及文档。
2. 禁止写成散文日记或逐轮复述；信息密度优先。
3. 在已有摘要基础上合并新溢出轮次；矛盾时以更新内容为准。
4. 摘要不超过指定字数；没有可保留事实则输出较短摘要，不要编造。"""


def invalidate_summary_if_needed(session: ChatSession, max_message_id: int) -> bool:
    """Clear summary when regenerate deleted messages the summary still covered.

    Returns True if the summary was cleared.
    """
    upto = int(getattr(session, "context_summary_upto_message_id", 0) or 0)
    mid = max(0, int(max_message_id or 0))
    if upto > mid:
        session.context_summary = ""
        session.context_summary_upto_message_id = 0
        return True
    return False


def summarize_incremental(
    prev_summary: str,
    overflow_msgs: list[dict],
    *,
    max_chars: int | None = None,
) -> str | None:
    """LLM-compress overflow turns into an updated summary. None = failure."""
    if not settings.context_summary_enabled:
        return None
    if not overflow_msgs:
        return (prev_summary or "").strip() or None
    budget = int(max_chars if max_chars is not None else settings.context_summary_max_chars)
    lines = []
    for m in overflow_msgs:
        role = "用户" if m.get("role") == "user" else "助手"
        content = str(m.get("content") or "")[:600]
        lines.append(f"{role}：{content}")
    transcript = "\n".join(lines)
    try:
        parsed = complete_json(
            [
                {"role": "system", "content": SUMMARY_SYSTEM},
                {
                    "role": "user",
                    "content": (
                        f"摘要上限约 {budget} 字。\n"
                        f"已有摘要：\n{(prev_summary or '').strip() or '（无）'}\n\n"
                        f"新溢出对话：\n{transcript}"
                    ),
                },
            ],
            role=Role.PLANNER,
        )
    except Exception:
        logger.exception("summarize_incremental LLM failed")
        return None
    if not isinstance(parsed, dict):
        return None
    summary = str(parsed.get("summary") or "").strip()
    if not summary:
        return None
    if len(summary) > budget:
        summary = summary[:budget]
    return summary


def refresh_session_context(
    db: Session,
    *,
    session_id: int,
    user_id: int,
    citations: list[dict] | None = None,
    document_ids: list[int] | None = None,
    analysis_summary: dict | None = None,
    artifact: dict | None = None,
) -> None:
    """Async-safe: refresh summary for overflow turns and merge working_state."""
    try:
        row = db.get(ChatSession, session_id)
        if row is None:
            return
        msgs = (
            db.query(Message)
            .filter(Message.session_id == session_id)
            .order_by(Message.id)
            .all()
        )
        history = [{"role": m.role, "content": m.content or "", "id": m.id} for m in msgs]
        turns = to_logical_turns(history)
        kept, overflow = recent_turns(turns, int(settings.max_context_turns))
        upto = int(getattr(row, "context_summary_upto_message_id", 0) or 0)

        # Only summarize overflow turns that include messages newer than upto.
        new_overflow: list[dict] = []
        max_id_in_overflow = upto
        for turn in overflow:
            for m in turn:
                mid = int(m.get("id") or 0)
                if mid > upto:
                    new_overflow.append({"role": m.get("role"), "content": m.get("content")})
                    if mid > max_id_in_overflow:
                        max_id_in_overflow = mid

        min_turns = max(1, int(settings.context_summary_min_overflow_turns))
        overflow_turn_count = len(overflow)
        if (
            settings.context_summary_enabled
            and settings.context_manager_enabled
            and overflow_turn_count >= min_turns
            and new_overflow
        ):
            updated = summarize_incremental(row.context_summary or "", new_overflow)
            if updated is not None:
                row.context_summary = updated
                # Mark coverage through the newest message still outside the window,
                # or the newest overflow id we actually fed in.
                covered = max_id_in_overflow
                if kept:
                    # Also advance past any messages that are still in overflow list
                    for turn in overflow:
                        for m in turn:
                            mid = int(m.get("id") or 0)
                            if mid > covered:
                                covered = mid
                row.context_summary_upto_message_id = covered

        ws = merge_working_state(
            load_working_state(row),
            document_ids=document_ids,
            citations=citations,
            analysis_summary=analysis_summary,
            artifact=artifact,
            compacted_turns=overflow_turn_count,
        )
        row.working_state = dump_working_state(ws)
        db.commit()
    except Exception:
        logger.exception("refresh_session_context failed session_id=%s", session_id)
        try:
            db.rollback()
        except Exception:
            pass


_handles: dict[int, "AsyncCompaction"] = {}
_handles_lock = threading.Lock()


def compaction_handle(session_id: int) -> "AsyncCompaction":
    key = int(session_id)
    with _handles_lock:
        handle = _handles.get(key)
        if handle is None:
            handle = AsyncCompaction(key)
            _handles[key] = handle
        return handle


def _coverage_id(row: ChatSession | None) -> int:
    if row is None:
        return 0
    return int(getattr(row, "context_summary_upto_message_id", 0) or 0)


def _max_message_id(db: Session, session_id: int) -> int:
    newest = (
        db.query(Message.id)
        .filter(Message.session_id == int(session_id))
        .order_by(Message.id.desc())
        .first()
    )
    if newest is None:
        return 0
    return int(newest[0])


def _usage_exceeds_compact_ratio(messages: list[dict] | None) -> bool:
    from app.agents.context.budget import TokenBudget, estimate_messages_tokens

    if not messages:
        return False
    budget = TokenBudget.from_settings()
    used = estimate_messages_tokens(messages)
    usable = budget.usable
    if usable <= 0:
        return True
    return (used / usable) >= float(settings.context_compact_ratio)


class AsyncCompaction:
    def __init__(self, session_id: int) -> None:
        self.session_id = int(session_id)
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._done = threading.Event()
        self._done.set()
        self._captured_upto = 0
        self._captured_max_id = 0
        self._user_id = 0
        self._result: tuple[str, int] | None = None
        self._failed = False

    def is_pending(self) -> bool:
        with self._lock:
            return self._thread is not None and not self._done.is_set()

    def maybe_start(
        self,
        db: Session,
        *,
        user_id: int,
        messages: list[dict] | None = None,
    ) -> None:
        if not settings.context_summary_enabled or not settings.context_manager_enabled:
            return
        if not _usage_exceeds_compact_ratio(messages):
            return
        row = db.get(ChatSession, self.session_id)
        if row is None:
            return
        captured_upto = _coverage_id(row)
        captured_max = _max_message_id(db, self.session_id)
        with self._lock:
            if self._thread is not None and not self._done.is_set():
                return
            if (
                self._captured_upto == captured_upto
                and self._captured_max_id == captured_max
                and self._result is not None
            ):
                return
            self._captured_upto = captured_upto
            self._captured_max_id = captured_max
            self._user_id = int(user_id)
            self._result = None
            self._failed = False
            self._done.clear()
            worker = threading.Thread(
                target=self._run,
                name=f"compact-{self.session_id}",
                daemon=True,
            )
            self._thread = worker
        worker.start()

    def take_ready(self, db: Session) -> bool:
        with self._lock:
            if self._thread is None:
                return False
            if not self._done.is_set():
                return False
            result = self._result
            failed = self._failed
            captured_upto = self._captured_upto
            self._thread = None
            self._result = None
        if failed or result is None:
            return False
        wrote = self._commit_if_current(db, result, captured_upto)
        row = db.get(ChatSession, self.session_id)
        if row is not None:
            db.refresh(row)
        return wrote

    def wait_for_pending(self, db: Session) -> bool:
        with self._lock:
            thread = self._thread
            done = self._done
        if thread is None:
            return False
        done.wait()
        return self.take_ready(db)

    def _run(self) -> None:
        from app.core.db import SessionLocal, set_rls_context

        db = SessionLocal()
        try:
            set_rls_context(db, int(self._user_id))
            candidate = self._compute(db)
            with self._lock:
                captured_upto = self._captured_upto
                captured_max = self._captured_max_id
            row = db.get(ChatSession, self.session_id)
            current_upto = _coverage_id(row)
            current_max = _max_message_id(db, self.session_id)
            if current_upto != captured_upto or current_max > captured_max:
                candidate = None
            with self._lock:
                self._result = candidate
                self._failed = candidate is None
        except Exception:
            logger.exception("background compaction failed session_id=%s", self.session_id)
            with self._lock:
                self._result = None
                self._failed = True
            try:
                db.rollback()
            except Exception:
                pass
        finally:
            db.close()
            self._done.set()

    def _compute(self, db: Session) -> tuple[str, int] | None:
        row = db.get(ChatSession, self.session_id)
        if row is None:
            return None
        msgs = (
            db.query(Message)
            .filter(Message.session_id == self.session_id)
            .order_by(Message.id)
            .all()
        )
        history = [{"role": m.role, "content": m.content or "", "id": m.id} for m in msgs]
        turns = to_logical_turns(history)
        kept, overflow = recent_turns(turns, int(settings.max_context_turns))
        upto = _coverage_id(row)
        new_overflow: list[dict] = []
        max_id_in_overflow = upto
        for turn in overflow:
            for item in turn:
                mid = int(item.get("id") or 0)
                if mid > upto:
                    new_overflow.append({"role": item.get("role"), "content": item.get("content")})
                    if mid > max_id_in_overflow:
                        max_id_in_overflow = mid
        min_turns = max(1, int(settings.context_summary_min_overflow_turns))
        if len(overflow) < min_turns or not new_overflow:
            return None
        updated = summarize_incremental(row.context_summary or "", new_overflow)
        if updated is None:
            return None
        covered = max_id_in_overflow
        if kept:
            for turn in overflow:
                for item in turn:
                    mid = int(item.get("id") or 0)
                    if mid > covered:
                        covered = mid
        return updated, covered

    def _commit_if_current(self, db: Session, result: tuple[str, int], captured_upto: int) -> bool:
        row = db.get(ChatSession, self.session_id)
        if row is None:
            return False
        db.refresh(row)
        current_upto = _coverage_id(row)
        if current_upto != captured_upto:
            return False
        summary, covered = result
        if covered < current_upto:
            return False
        row.context_summary = summary
        row.context_summary_upto_message_id = covered
        db.commit()
        return True


def maybe_start_compaction(
    db: Session,
    *,
    session_id: int,
    user_id: int,
    messages: list[dict] | None = None,
) -> None:
    compaction_handle(session_id).maybe_start(db, user_id=user_id, messages=messages)


def take_ready_compaction(db: Session, *, session_id: int) -> bool:
    return compaction_handle(session_id).take_ready(db)


def wait_for_pending_compaction(db: Session, *, session_id: int) -> bool:
    return compaction_handle(session_id).wait_for_pending(db)
