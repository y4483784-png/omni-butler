from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    text as sql_text,
)

from app.core.db import Base


def _utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    external_id = Column(String, unique=True, index=True)  # login username
    name = Column(String, default="")
    password_hash = Column(String, default="")
    is_active = Column(Integer, default=1)  # 1=active (SQLite-friendly bool)
    is_admin = Column(Integer, default=0)


class Session(Base):
    __tablename__ = "sessions"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    title = Column(String, default="新会话")
    pending_calendar = Column(Text, default="")  # JSON draft while a calendar flow is incomplete
    # ContextManager (H5): compacted older turns + working-state metadata (not UI history)
    context_summary = Column(Text, default="")
    context_summary_upto_message_id = Column(Integer, default=0)
    working_state = Column(Text, default="")  # JSON: evidence refs, last analysis, doc ids
    doorbell = Column(Boolean, nullable=False, default=False, server_default=false())
    loop_suspended_at = Column(DateTime, nullable=True)
    tool_names = Column(Text, nullable=False, default="", server_default="")
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


SESSION_EVENT_KINDS = ("message", "step", "status", "confirm", "notice")

SESSION_INBOX_KINDS = ("steer", "followup")
SESSION_INBOX_STATUSES = ("pending", "promoted", "consumed", "cancelled", "refused")
SESSION_INBOX_RECEIPTS = ("queued", "refused", "withdrawn", "not_withdrawn", "")


class SessionCursor(Base):
    __tablename__ = "session_cursors"
    session_id = Column(Integer, ForeignKey("sessions.id"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    published_seq = Column(Integer, nullable=False, default=0, server_default=sql_text("0"))


class SessionEvent(Base):
    __tablename__ = "session_events"
    __table_args__ = (
        CheckConstraint(
            "kind IN ({})".format(", ".join(repr(kind) for kind in SESSION_EVENT_KINDS)),
            name="ck_session_events_kind",
        ),
        UniqueConstraint("session_id", "seq", name="uq_session_events_session_seq"),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    seq = Column(Integer, nullable=False)
    kind = Column(String, nullable=False)
    body = Column(Text, nullable=False, default="", server_default=sql_text("''"))


class SessionInbox(Base):
    __tablename__ = "session_inbox"
    __table_args__ = (
        CheckConstraint(
            "kind IN ({})".format(", ".join(repr(kind) for kind in SESSION_INBOX_KINDS)),
            name="ck_session_inbox_kind",
        ),
        CheckConstraint(
            "status IN ({})".format(", ".join(repr(status) for status in SESSION_INBOX_STATUSES)),
            name="ck_session_inbox_status",
        ),
        UniqueConstraint("session_id", "enqueued_seq", name="uq_session_inbox_session_seq"),
        Index("ix_session_inbox_session_kind_seq", "session_id", "kind", "enqueued_seq"),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False, index=True)
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=True)
    kind = Column(String, nullable=False)
    text = Column(Text, nullable=False, default="", server_default=sql_text("''"))
    status = Column(String, nullable=False)
    receipt = Column(String, nullable=False, default="", server_default=sql_text("''"))
    enqueued_seq = Column(Integer, nullable=False)
    after_seq = Column(Integer, nullable=False, default=0, server_default=sql_text("0"))
    task_run_id = Column(Integer, ForeignKey("task_runs.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), index=True)
    role = Column(String)  # user | assistant
    content = Column(Text)
    reasoning = Column(Text, nullable=True)
    citations = Column(Text, default="")  # JSON list of {index, filename, snippet}
    schedule_card = Column(Text, default="")  # JSON object for calendar action card
    artifact = Column(Text, default="")  # JSON: kind/title/language/content for chart/code panel
    feedback = Column(String, default="")  # "" | up | down
    created_at = Column(DateTime, default=_utcnow)


class ScheduleConfirmClaim(Base):
    __tablename__ = "schedule_confirm_claims"
    __table_args__ = (
        Index(
            "uq_schedule_confirm_open_write",
            "user_id",
            "action",
            "fingerprint",
            unique=True,
            sqlite_where=sql_text("status IN ('open', 'unknown')"),
            postgresql_where=sql_text("status IN ('open', 'unknown')"),
        ),
    )
    token = Column(String, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), index=True)
    status = Column(String, default="open")
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    action = Column(String, nullable=False, default="")
    fingerprint = Column(String, nullable=False, default="")
    scope = Column(String, nullable=False, default="")
    generation_ids = Column(Text, nullable=False, default="[]")
    remote_request_id = Column(String, nullable=False, default="")
    intent_version = Column(Integer, nullable=False, default=1, server_default=sql_text("1"))
    armed_at = Column(DateTime, nullable=True)
    confirm_until = Column(DateTime, nullable=True)
    device_id = Column(Integer, ForeignKey("desktop_devices.id"), nullable=True)
    payload_json = Column(Text, nullable=True)
    result_text = Column(Text, nullable=True)


TASK_RUN_STATUSES = (
    "running",
    "waiting_person",
    "waiting_resource",
    "completed",
    "stopped",
)

TASK_RUN_KINDS = ("turn", "job")

WEB_CONSTRAINTS = ("allow", "forbid")


class TaskRun(Base):
    __tablename__ = "task_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ({})".format(", ".join(repr(status) for status in TASK_RUN_STATUSES)),
            name="ck_task_runs_status",
        ),
        CheckConstraint(
            "kind IN ({})".format(", ".join(repr(kind) for kind in TASK_RUN_KINDS)),
            name="ck_task_runs_kind",
        ),
        CheckConstraint(
            "web_constraint IN ({})".format(", ".join(repr(item) for item in WEB_CONSTRAINTS)),
            name="ck_task_runs_web",
        ),
        UniqueConstraint("user_id", "generation", name="uq_task_runs_user_generation"),
        Index("ix_task_runs_session_status", "user_id", "session_id", "status"),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False, index=True)
    generation = Column(Integer, nullable=False)
    status = Column(String, nullable=False)
    allowed_tools = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_utcnow)
    kind = Column(String, nullable=False, default="turn", server_default=sql_text("'turn'"))
    goal = Column(Text, nullable=False, default="", server_default=sql_text("''"))
    web_constraint = Column(String, nullable=False, default="allow", server_default=sql_text("'allow'"))
    web_constraint_message_id = Column(Integer, nullable=True)
    intent_version = Column(Integer, nullable=False, default=1, server_default=sql_text("1"))
    last_progress_at = Column(DateTime, nullable=True)
    observed_progress_at = Column(DateTime, nullable=True)
    notice_progress_at = Column(DateTime, nullable=True)
    dispatch_token = Column(String, nullable=True)
    dispatch_epoch = Column(Integer, nullable=False, default=0, server_default=sql_text("0"))
    dispatch_until = Column(DateTime, nullable=True)
    exec_token = Column(String, nullable=True)
    exec_epoch = Column(Integer, nullable=False, default=0, server_default=sql_text("0"))
    hold_until = Column(DateTime, nullable=True)
    continuation_due = Column(Boolean, nullable=False, default=False, server_default=false())
    effect_ack_at = Column(DateTime, nullable=True)


TASK_STEP_PHASES = (
    "calls_saved",
    "awaiting_results",
    "results_ready",
    "final_answer",
)

TOOL_CALL_STATES = (
    "pending",
    "running",
    "awaiting_confirm",
    "awaiting_desktop",
    "result",
    "rejected",
    "expired",
    "cancelled",
    "unknown",
)

DESKTOP_WORK_STATUSES = (
    "queued",
    "claimed",
    "done",
    "failed",
    "cancelled",
)


class TaskStep(Base):
    __tablename__ = "task_steps"
    __table_args__ = (
        CheckConstraint(
            "phase IN ({})".format(", ".join(repr(item) for item in TASK_STEP_PHASES)),
            name="ck_task_steps_phase",
        ),
        UniqueConstraint("task_run_id", "seq", name="uq_task_steps_run_seq"),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    task_run_id = Column(Integer, ForeignKey("task_runs.id"), nullable=False, index=True)
    seq = Column(Integer, nullable=False)
    phase = Column(String, nullable=False)
    content = Column(Text, nullable=False, default="", server_default=sql_text("''"))
    reasoning_content = Column(Text, nullable=False, default="", server_default=sql_text("''"))


class ToolCall(Base):
    __tablename__ = "tool_calls"
    __table_args__ = (
        CheckConstraint(
            "state IN ({})".format(", ".join(repr(item) for item in TOOL_CALL_STATES)),
            name="ck_tool_calls_state",
        ),
        UniqueConstraint("task_step_id", "tool_call_id", name="uq_tool_calls_step_call"),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    task_step_id = Column(Integer, ForeignKey("task_steps.id"), nullable=False, index=True)
    tool_call_id = Column(String, nullable=False)
    position = Column(Integer, nullable=False)
    name = Column(String, nullable=False)
    arguments = Column(Text, nullable=False, default="", server_default=sql_text("''"))
    state = Column(String, nullable=False)
    claim_token = Column(String, nullable=True)
    intent_version = Column(Integer, nullable=False, default=1, server_default=sql_text("1"))
    result = Column(Text, nullable=True)
    owner_token = Column(String, nullable=True)
    attempt = Column(Integer, nullable=True)
    unresolved_at = Column(DateTime, nullable=True)


class TaskDelivery(Base):
    """One accepted pool execution. The id is the identity, not the pid tuple."""

    __tablename__ = "task_deliveries"
    delivery_id = Column(String, primary_key=True)
    worker_incarnation = Column(String, nullable=False)
    celery_request_id = Column(String, nullable=False)
    child_pid = Column(Integer, nullable=False)
    task_run_id = Column(Integer, ForeignKey("task_runs.id"), nullable=True, index=True)
    exited_at = Column(DateTime, nullable=True)
    exitcode = Column(String, nullable=True)
    created_at = Column(DateTime, default=_utcnow)


class ToolCallAttempt(Base):
    __tablename__ = "tool_call_attempts"
    __table_args__ = (
        UniqueConstraint("tool_call_pk", "owner_token", "attempt", name="uq_tool_call_attempts"),
    )
    id = Column(Integer, primary_key=True)
    tool_call_pk = Column(Integer, ForeignKey("tool_calls.id"), nullable=False, index=True)
    owner_token = Column(String, nullable=False)
    attempt = Column(Integer, nullable=False)
    delivery_id = Column(String, ForeignKey("task_deliveries.delivery_id"), nullable=False, index=True)
    handed_off_at = Column(DateTime, nullable=True)


class ToolCallEffect(Base):
    __tablename__ = "tool_call_effects"
    __table_args__ = (
        Index(
            "uq_tool_call_effects_attributed",
            "tool_call_pk",
            "owner_token",
            "attempt",
            unique=True,
            sqlite_where=sql_text("owner_token IS NOT NULL"),
            postgresql_where=sql_text("owner_token IS NOT NULL"),
        ),
        Index(
            "uq_tool_call_effects_unattributed",
            "tool_call_pk",
            "body",
            unique=True,
            sqlite_where=sql_text("owner_token IS NULL"),
            postgresql_where=sql_text("owner_token IS NULL"),
        ),
    )
    id = Column(Integer, primary_key=True)
    tool_call_pk = Column(Integer, ForeignKey("tool_calls.id"), nullable=False, index=True)
    owner_token = Column(String, nullable=True)
    attempt = Column(Integer, nullable=True)
    body = Column(Text, nullable=False, default="", server_default=sql_text("''"))


class ToolCallEffectConflict(Base):
    __tablename__ = "tool_call_effect_conflicts"
    id = Column(Integer, primary_key=True)
    tool_call_pk = Column(Integer, ForeignKey("tool_calls.id"), nullable=False, index=True)
    owner_token = Column(String, nullable=False)
    attempt = Column(Integer, nullable=False)
    body = Column(Text, nullable=False, default="", server_default=sql_text("''"))


class Document(Base):
    """Knowledge-base file metadata (Phase 2 min slice)."""

    __tablename__ = "documents"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, default=1)
    filename = Column(String)
    stored_path = Column(String, default="")  # MinIO/S3 object key; legacy rows may hold absolute paths
    status = Column(String, default="pending")  # pending | processing | ready | failed
    stage = Column(String, default="pending")  # pending | parsing | chunking | embedding | ready | failed
    error = Column(String, default="")
    chunk_count = Column(Integer, default=0)
    char_count = Column(Integer, default=0)
    warning = Column(String, default="")  # e.g. low text / OCR used
    parser_version = Column(Integer, default=0)
    ingest_task_id = Column(String, default="", index=True)
    ingest_started_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_utcnow)


class Chunk(Base):
    """Text chunk stored in SQLite for keyword retrieval (Qdrant later)."""

    __tablename__ = "chunks"
    id = Column(Integer, primary_key=True)
    document_id = Column(Integer, ForeignKey("documents.id"), index=True)
    chunk_index = Column(Integer, default=0)
    content = Column(Text)
    kind = Column(String, default="text")  # text | heading | table | ocr | schema | page
    heading = Column(String, default="")
    page = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=_utcnow)


class CalendarEvent(Base):
    """Local calendar event for Phase 3 calendar actions."""

    __tablename__ = "calendar_events"
    __table_args__ = (
        Index(
            "uq_calendar_events_external",
            "user_id",
            "provider",
            "external_id",
            unique=True,
            sqlite_where=sql_text("external_id <> ''"),
            postgresql_where=sql_text("external_id <> ''"),
        ),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, default=1)
    title = Column(String, default="")
    start_at = Column(DateTime, index=True)
    end_at = Column(DateTime, index=True)
    participants = Column(Text, default="[]")  # JSON string list
    status = Column(String, default="active")  # active | cancelled
    # Reserved for an external calendar. Local rows keep these at the defaults.
    timezone = Column(String, default="")
    location = Column(String, default="")
    description = Column(Text, default="")
    external_id = Column(String, default="")
    provider = Column(String, default="local")
    created_at = Column(DateTime, default=_utcnow)


class CalendarConnection(Base):
    """One Google account per user. Access and refresh tokens are Fernet ciphertext."""

    __tablename__ = "calendar_connections"
    __table_args__ = (
        CheckConstraint("provider = 'google'", name="ck_calendar_connections_provider"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    provider = Column(String, nullable=False, default="google")
    google_sub = Column(String, nullable=False, default="")
    account_email = Column(String, nullable=False, default="")
    access_token = Column(Text, nullable=False, default="")
    refresh_token = Column(Text, nullable=False, default="")
    token_expiry = Column(DateTime, nullable=True)
    scopes = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class ToolAuditLog(Base):
    """Durable harness/tool audit (Open WebUI-style). JSONL remains a local backup."""

    __tablename__ = "tool_audit_logs"
    id = Column(Integer, primary_key=True)
    request_id = Column(String, default="", index=True)
    user_id = Column(Integer, index=True, nullable=True)
    tool = Column(String, default="")
    decision = Column(String, default="")  # allow | deny | error
    risk = Column(String, default="")
    reason = Column(String, default="")
    engine = Column(String, default="")
    ok = Column(Integer, nullable=True)
    evidence_count = Column(Integer, default=0)
    elapsed_ms = Column(Integer, default=0)
    args = Column(Text, default="{}")
    created_at = Column(DateTime, default=_utcnow, index=True)


EVENT_RECEIPT_STATES = (
    "received",
    "dispatched",
    "external_success",
)

EVENT_RECEIPT_ROUTES = (
    "noise",
    "held",
    "passthrough",
    "opened",
    "stopped",
    "queued",
    "kept",
    "reissued",
    "filed",
)


class EventReceipt(Base):
    """One inbound delivery. State is not a task status.

    ``received`` is acceptance into the inbox. ``dispatched`` is a new task.
    ``external_success`` is a confirmed write the other side accepted.
    ``route`` records which inbox rule fired. It does not merge ``completed``
    and ``stopped``.
    """

    __tablename__ = "event_receipts"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "source",
            "delivery_id",
            name="uq_event_receipts_delivery",
        ),
        CheckConstraint(
            "state IN ({})".format(", ".join(repr(item) for item in EVENT_RECEIPT_STATES)),
            name="ck_event_receipts_state",
        ),
        CheckConstraint(
            "route IN ({})".format(", ".join(repr(item) for item in EVENT_RECEIPT_ROUTES)),
            name="ck_event_receipts_route",
        ),
        CheckConstraint(
            "state <> 'external_success' OR external_request_id <> ''",
            name="ck_event_receipts_external",
        ),
        Index("ix_event_receipts_user_generation", "user_id", "generation"),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False, index=True)
    source = Column(String, nullable=False)
    delivery_id = Column(String, nullable=False)
    fingerprint = Column(String, nullable=False, default="")
    state = Column(String, nullable=False, default="received")
    route = Column(String, nullable=False)
    generation = Column(Integer, nullable=True)
    task_run_id = Column(Integer, ForeignKey("task_runs.id"), nullable=True)
    claim_token = Column(String, nullable=False, default="")
    external_request_id = Column(String, nullable=False, default="")
    body = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class MailAcceptance(Base):
    __tablename__ = "mail_acceptances"
    __table_args__ = (
        UniqueConstraint("user_id", "remote_request_id", name="uq_mail_acceptances_remote"),
        UniqueConstraint("user_id", "delivery_id", name="uq_mail_acceptances_delivery"),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    remote_request_id = Column(String, nullable=False)
    delivery_id = Column(String, nullable=False)
    recipients = Column(Text, nullable=False, default="[]")
    subject = Column(Text, nullable=False, default="")
    body = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=_utcnow)


class ErrandRecord(Base):
    __tablename__ = "errand_records"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_errand_records_idempotency"),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    idempotency_key = Column(String, nullable=False)
    merchant_key = Column(String, nullable=False, default="")
    order_id = Column(String, nullable=False, default="")
    created_at = Column(DateTime, default=_utcnow)


class ErrandVault(Base):
    __tablename__ = "errand_vault"
    __table_args__ = (
        UniqueConstraint("user_id", "merchant_key", "kind", name="uq_errand_vault_kind"),
        CheckConstraint("kind IN ('login', 'pay')", name="ck_errand_vault_kind"),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    merchant_key = Column(String, nullable=False)
    kind = Column(String, nullable=False)
    ciphertext = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class MerchantConnector(Base):
    __tablename__ = "merchant_connectors"
    __table_args__ = (
        UniqueConstraint("merchant_key", name="uq_merchant_connectors_key"),
    )
    id = Column(Integer, primary_key=True)
    merchant_key = Column(String, nullable=False)
    place_url = Column(Text, nullable=False, default="")
    lookup_url = Column(Text, nullable=False, default="")
    needs_login = Column(Integer, nullable=False, default=0)


class MemoryItem(Base):
    """Cross-session long-term memory (LangGraph-store inspired: user namespace + key)."""

    __tablename__ = "memories"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, default=1)
    kind = Column(String, default="preference")  # identity | preference | entity
    key = Column(String, default="")  # upsert key within (user_id, kind)
    content = Column(Text, default="")
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


LEDGER_SOURCES = ("turn", "panel", "store", "settle")
LEDGER_ACTORS = ("turn", "person")
LEDGER_DECISIONS = ("restored", "discarded")
SOURCE_ACTOR = {
    "turn": "turn",
    "panel": "person",
    "store": "person",
    "settle": "person",
}
LEDGER_SOURCE_ACTOR_SQL = "(" + " OR ".join(
    f"(source = {source!r} AND actor = {actor!r})" for source, actor in SOURCE_ACTOR.items()
) + ")"


class MemoryLedger(Base):
    """One append-only statement of a memory change. Settle flips pending and decision only."""

    __tablename__ = "memory_ledger"
    __table_args__ = (
        CheckConstraint(
            "source IN ({})".format(", ".join(repr(item) for item in LEDGER_SOURCES)),
            name="ck_memory_ledger_source",
        ),
        CheckConstraint(
            "actor IN ({})".format(", ".join(repr(item) for item in LEDGER_ACTORS)),
            name="ck_memory_ledger_actor",
        ),
        CheckConstraint(LEDGER_SOURCE_ACTOR_SQL, name="ck_memory_ledger_source_actor"),
        CheckConstraint(
            "decision IS NULL OR decision IN ({})".format(
                ", ".join(repr(item) for item in LEDGER_DECISIONS)
            ),
            name="ck_memory_ledger_decision",
        ),
        CheckConstraint("pending IN (0, 1)", name="ck_memory_ledger_pending"),
        Index(
            "uq_memory_ledger_turn",
            "user_id",
            "source_ref",
            "kind",
            "key",
            unique=True,
            sqlite_where=sql_text("source = 'turn'"),
            postgresql_where=sql_text("source = 'turn'"),
        ),
        Index(
            "uq_memory_ledger_settle",
            "user_id",
            "source_ref",
            unique=True,
            sqlite_where=sql_text("source = 'settle'"),
            postgresql_where=sql_text("source = 'settle'"),
        ),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String, nullable=False, default="")
    key = Column(String, nullable=False, default="")
    source = Column(String, nullable=False)
    actor = Column(String, nullable=False)
    before = Column(Text, nullable=False, default="")
    after = Column(Text, nullable=False, default="")
    pending = Column(Integer, nullable=False, default=0)
    decision = Column(String, nullable=True)
    source_ref = Column(String, nullable=False, default="")
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


LLM_CALL_ROLES = ("chat", "planner", "router", "judge")
TASK_IMAGE_MEDIA = ("image/jpeg", "image/png", "image/gif", "image/webp")
TASK_IMAGE_PURGE = ("ready", "pending_delete", "staged", "tombstone")


class LlmCall(Base):
    __tablename__ = "llm_calls"
    __table_args__ = (
        CheckConstraint(
            "role IN ({})".format(", ".join(repr(role) for role in LLM_CALL_ROLES)),
            name="ck_llm_calls_role",
        ),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    generation = Column(Integer, nullable=True)
    role = Column(String, nullable=False)
    model = Column(String, nullable=False)
    prompt_tokens = Column(Integer, nullable=True)
    completion_tokens = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=_utcnow)


class TaskImage(Base):
    __tablename__ = "task_images"
    __table_args__ = (
        CheckConstraint(
            "media_type IN ({})".format(", ".join(repr(item) for item in TASK_IMAGE_MEDIA)),
            name="ck_task_images_media",
        ),
        CheckConstraint(
            "purge_state IN ({})".format(", ".join(repr(item) for item in TASK_IMAGE_PURGE)),
            name="ck_task_images_purge",
        ),
        Index("ix_task_images_task_run_id", "task_run_id"),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    task_run_id = Column(Integer, ForeignKey("task_runs.id"), nullable=False)
    media_type = Column(String, nullable=False)
    byte_length = Column(Integer, nullable=False)
    sha256 = Column(String, nullable=False)
    storage_key = Column(String, nullable=False)
    purge_state = Column(String, nullable=False, default="ready")
    created_at = Column(DateTime, default=_utcnow)


class DesktopDevice(Base):
    __tablename__ = "desktop_devices"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_desktop_devices_token_hash"),
    )
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    token_hash = Column(String, nullable=False)
    label = Column(String, nullable=False)
    origin = Column(String, nullable=False, default="manual", server_default=sql_text("'manual'"))
    created_at = Column(DateTime, default=_utcnow)
    revoked_at = Column(DateTime, nullable=True)


class DesktopWorkItem(Base):
    __tablename__ = "desktop_work_items"
    __table_args__ = (
        CheckConstraint(
            "status IN ({})".format(", ".join(repr(item) for item in DESKTOP_WORK_STATUSES)),
            name="ck_desktop_work_items_status",
        ),
        UniqueConstraint("tool_call_pk", name="uq_desktop_work_items_tool_call"),
        Index("ix_desktop_work_items_user_status", "user_id", "status"),
    )
    request_id = Column(String, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    device_id = Column(Integer, ForeignKey("desktop_devices.id"), nullable=True)
    task_run_id = Column(Integer, ForeignKey("task_runs.id"), nullable=False, index=True)
    tool_call_pk = Column(Integer, ForeignKey("tool_calls.id"), nullable=False)
    tool_call_id = Column(String, nullable=False)
    action = Column(String, nullable=False)
    payload_json = Column(Text, nullable=False, default="", server_default=sql_text("''"))
    status = Column(String, nullable=False, default="queued")
    result_text = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    claimed_at = Column(DateTime, nullable=True)
