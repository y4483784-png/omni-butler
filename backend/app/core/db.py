from __future__ import annotations

import collections
import logging
import random
import re
import time

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker, declarative_base
from sqlalchemy.pool import NullPool

from app.core.config import settings

_IS_SQLITE = settings.database_url.startswith("sqlite")
_MIGRATE_URL = (settings.database_migrate_url or "").strip() or settings.database_url
_ROLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_LOCK_BACKOFF_S = (0.020, 0.050, 0.120)
logger = logging.getLogger(__name__)


def _sqlite_is_memory(url) -> bool:
    parsed = make_url(url)
    if (parsed.database or "") == ":memory:":
        return True
    mode = parsed.query.get("mode")
    if mode == "memory":
        return True
    if isinstance(mode, (list, tuple)) and "memory" in mode:
        return True
    return "mode=memory" in parsed.render_as_string(hide_password=False)


def _install_file_sqlite_pragmas(target: Engine) -> None:
    @event.listens_for(target, "connect")
    def _set_pragmas(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=15000")
            cursor.execute("PRAGMA journal_size_limit=67108864")
            cursor.execute("PRAGMA temp_store=MEMORY")
        finally:
            cursor.close()


def _make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        if _sqlite_is_memory(url):
            return create_engine(url, connect_args={"check_same_thread": False})
        built = create_engine(
            url,
            poolclass=NullPool,
            connect_args={"check_same_thread": False, "timeout": 30.0},
        )
        _install_file_sqlite_pragmas(built)
        return built
    return create_engine(
        url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        pool_recycle=1800,
    )


engine = _make_engine(settings.database_url)
ddl_engine = (
    engine if _MIGRATE_URL == settings.database_url else _make_engine(_MIGRATE_URL)
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
# Superuser / migrate engine: Beat and other cross-tenant jobs. FORCE RLS does not
# apply to the table owner; the runtime `omni_app` pool cannot see other tenants.
MaintenanceSessionLocal = sessionmaker(bind=ddl_engine, autoflush=False, autocommit=False)
Base = declarative_base()


def _clear_rls_on_checkout(dbapi_connection, connection_record, connection_proxy) -> None:
    """Drop tenant GUC when a pooled connection is reused (prevents cross-request leak)."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("SELECT set_config('app.current_user_id', '', false)")
    finally:
        cursor.close()


def _restore_rls_after_begin(session, transaction, connection) -> None:
    """Re-apply tenant GUC for each new transaction.

    SQLAlchemy 2 releases the pooled connection on COMMIT. The next statement
    checks out a connection (checkout listener clears GUC) and begins a new
    transaction, so SET/SET LOCAL from the previous transaction is gone.
    """
    uid = session.info.get("rls_user_id")
    if not uid:
        return
    connection.execute(
        text("SELECT set_config('app.current_user_id', :uid, true)"),
        {"uid": str(int(uid))},
    )


if not _IS_SQLITE:
    event.listen(engine, "checkout", _clear_rls_on_checkout)
    event.listen(Session, "after_begin", _restore_rls_after_begin)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def maintenance_session() -> Session:
    """Session on the migrate/owner engine for cross-tenant maintenance.

    Celery Beat stale-ingest recovery and privileged `documents.user_id` lookup
    must not use `SessionLocal()` (omni_app + FORCE RLS → empty result set).
    """
    return MaintenanceSessionLocal()


def set_rls_context(db: Session, user_id: int) -> None:
    """Postgres RLS tenant context; no-op on SQLite.

    Stores user_id on the Session so after_begin can SET LOCAL again after every
    COMMIT (SQLAlchemy starts a new transaction/connection). Checkout still
    clears leftover session-level GUC so pooled connections cannot leak tenants.
    """
    if _IS_SQLITE:
        return
    db.info["rls_user_id"] = int(user_id)
    db.execute(
        text("SELECT set_config('app.current_user_id', :uid, true)"),
        {"uid": str(int(user_id))},
    )


def sqlite_file_url(path) -> str:
    return URL.create("sqlite", database=str(path)).render_as_string(hide_password=False)


class _SnapshotDeque(collections.deque):
    """Iterate a copy so a listener can remove itself during dispatch."""

    def __iter__(self):
        return iter([self[index] for index in range(len(self))])


def begin_immediate(session: Session) -> None:
    bind = session.get_bind()
    if bind is None or bind.dialect.name != "sqlite":
        return
    if session.info.get("sqlite_immediate"):
        return
    connection = session.connection()
    raw = connection.connection.dbapi_connection
    if raw.in_transaction:
        raise RuntimeError(
            "begin_immediate entered while a non-IMMEDIATE SQLite transaction is already open"
        )
    session.info["sqlite_immediate"] = True
    try:
        raw.isolation_level = None
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    except Exception:
        session.info.pop("sqlite_immediate", None)
        raise
    done = False

    def _restore(session, transaction) -> None:
        nonlocal done
        if transaction.parent is not None:
            return
        if done:
            return
        done = True
        event.remove(session, "after_transaction_end", _restore)
        try:
            raw.isolation_level = ""
        except Exception:
            pass
        session.info.pop("sqlite_immediate", None)

    event.listen(session, "after_transaction_end", _restore)
    bucket = session.dispatch.after_transaction_end
    live = bucket.listeners
    if isinstance(live, collections.deque) and not isinstance(live, _SnapshotDeque):
        bucket.listeners = _SnapshotDeque(live)


def run_with_sqlite_retry(fn, *, session=None):
    attempt = 0
    while True:
        try:
            return fn()
        except OperationalError as exc:
            message = str(exc).lower()
            locked = "database is locked" in message or "database is busy" in message
            if not locked or attempt >= 3:
                raise
            if session is not None:
                session.rollback()
            time.sleep(_LOCK_BACKOFF_S[attempt] * random.uniform(0.5, 1.0))
            attempt += 1


def checkpoint_wal(*, closing: bool = False) -> None:
    if engine.dialect.name != "sqlite" or _sqlite_is_memory(engine.url):
        return
    with engine.connect() as conn:
        if not closing:
            conn.exec_driver_sql("PRAGMA wal_checkpoint(PASSIVE)")
            return
        conn.exec_driver_sql("PRAGMA busy_timeout=0")
        try:
            row = conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            busy = 0 if row is None else int(row[0])
            if busy != 0:
                conn.exec_driver_sql("PRAGMA wal_checkpoint(PASSIVE)")
        finally:
            conn.exec_driver_sql("PRAGMA busy_timeout=15000")


def _sqlite_add_column_if_missing(table: str, column: str, coltype: str) -> None:
    if not settings.database_url.startswith("sqlite"):
        return
    with engine.connect() as conn:
        rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
        names = {r[1] for r in rows}
        if not names:
            return
        if column not in names:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {coltype}"))
            conn.commit()


_LEGACY_LOOP_CLOSED = "旧任务已结束，请再发一次"
_OPEN_LOOP_STATUSES = "('running', 'waiting_person', 'waiting_resource')"
_TERMINAL_CALL_STATES = "('result', 'rejected', 'expired', 'cancelled', 'unknown')"


def _table_present(conn, name: str) -> bool:
    if conn.dialect.name == "sqlite":
        row = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'table' AND name = :name"),
            {"name": name},
        ).fetchone()
        return row is not None
    row = conn.execute(text("SELECT to_regclass(:name)"), {"name": name}).scalar()
    return row is not None


def close_extra_open_loops(conn) -> None:
    """Keep the newest open job. Stop extras, cancel their calls, and leave a note."""
    if not _table_present(conn, "task_runs"):
        return
    extras = conn.execute(
        text(
            "SELECT id, session_id FROM task_runs AS newer "
            "WHERE kind = 'job' "
            f"AND status IN {_OPEN_LOOP_STATUSES} "
            "AND generation < ("
            "SELECT MAX(older.generation) FROM task_runs AS older "
            "WHERE older.session_id = newer.session_id "
            "AND older.kind = 'job' "
            f"AND older.status IN {_OPEN_LOOP_STATUSES}"
            ")"
        )
    ).fetchall()
    if not extras:
        return
    noted: set[int] = set()
    can_cancel = _table_present(conn, "task_steps") and _table_present(conn, "tool_calls")
    can_note = _table_present(conn, "messages")
    for row_id, session_id in extras:
        extra_id = int(row_id)
        if can_cancel:
            conn.execute(
                text(
                    "UPDATE tool_calls SET state = 'cancelled' "
                    f"WHERE state NOT IN {_TERMINAL_CALL_STATES} "
                    "AND task_step_id IN ("
                    "SELECT id FROM task_steps WHERE task_run_id = :task_id"
                    ")"
                ),
                {"task_id": extra_id},
            )
        conn.execute(
            text(
                "UPDATE task_runs SET status = 'stopped', exec_token = NULL, "
                "hold_until = NULL, dispatch_token = NULL, dispatch_until = NULL "
                "WHERE id = :id"
            ),
            {"id": extra_id},
        )
        session_key = int(session_id)
        if can_note and session_key not in noted:
            conn.execute(
                text(
                    "INSERT INTO messages (session_id, role, content, citations, schedule_card, artifact) "
                    "VALUES (:session_id, 'assistant', :content, '', '', '')"
                ),
                {"session_id": session_key, "content": _LEGACY_LOOP_CLOSED},
            )
            noted.add(session_key)


def _close_extra_open_loops() -> None:
    """Keep the newest open job per session so the unique index can be created."""
    target = engine if _IS_SQLITE else ddl_engine
    try:
        with target.connect() as conn:
            close_extra_open_loops(conn)
            conn.commit()
    except Exception:
        logger.exception("legacy open loops were not closed")


def _ensure_one_open_loop_index() -> None:
    """At most one open kind=job row per session."""
    _close_extra_open_loops()
    statement = (
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_task_runs_one_open_loop "
        "ON task_runs (session_id) "
        "WHERE kind = 'job' AND status IN ('running', 'waiting_person', 'waiting_resource')"
    )
    target = engine if _IS_SQLITE else ddl_engine
    try:
        with target.connect() as conn:
            conn.execute(text(statement))
            conn.commit()
    except Exception:
        logger.exception("one open loop index was not created")


def _postgres_add_column_if_missing(table: str, column: str, coltype: str) -> None:
    """Lightweight safety net when alembic was skipped or ran against another DB."""
    if _IS_SQLITE:
        return
    with ddl_engine.connect() as conn:
        conn.execute(
            text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {coltype}")
        )
        conn.commit()


def _ensure_schedule_confirm_fingerprint() -> None:
    """Columns and the open-write key from alembic 0012. create_all does not alter an existing table."""
    bind = engine if _IS_SQLITE else ddl_engine
    with bind.connect() as conn:
        if _IS_SQLITE:
            found = conn.execute(
                text(
                    "SELECT 1 FROM sqlite_master "
                    "WHERE type = 'table' AND name = 'schedule_confirm_claims'"
                )
            ).scalar()
            if not found:
                return
            rows = conn.execute(text("PRAGMA table_info(schedule_confirm_claims)")).fetchall()
            names = {row[1] for row in rows}
            statements = []
            if "action" not in names:
                statements.append(
                    "ALTER TABLE schedule_confirm_claims ADD COLUMN action TEXT NOT NULL DEFAULT ''"
                )
            if "fingerprint" not in names:
                statements.append(
                    "ALTER TABLE schedule_confirm_claims ADD COLUMN fingerprint TEXT NOT NULL DEFAULT ''"
                )
            if "scope" not in names:
                statements.append(
                    "ALTER TABLE schedule_confirm_claims ADD COLUMN scope TEXT NOT NULL DEFAULT ''"
                )
            if "generation_ids" not in names:
                statements.append(
                    "ALTER TABLE schedule_confirm_claims "
                    "ADD COLUMN generation_ids TEXT NOT NULL DEFAULT '[]'"
                )
            if "remote_request_id" not in names:
                statements.append(
                    "ALTER TABLE schedule_confirm_claims "
                    "ADD COLUMN remote_request_id TEXT NOT NULL DEFAULT ''"
                )
            for statement in statements:
                conn.execute(text(statement))
        else:
            for name, coltype in (
                ("action", "VARCHAR DEFAULT ''"),
                ("fingerprint", "VARCHAR DEFAULT ''"),
                ("scope", "VARCHAR DEFAULT ''"),
                ("generation_ids", "TEXT DEFAULT '[]'"),
                ("remote_request_id", "VARCHAR DEFAULT ''"),
            ):
                conn.execute(
                    text(
                        "ALTER TABLE schedule_confirm_claims "
                        f"ADD COLUMN IF NOT EXISTS {name} {coltype}"
                    )
                )
        conn.execute(text("UPDATE schedule_confirm_claims SET action = COALESCE(action, '')"))
        conn.execute(
            text(
                "UPDATE schedule_confirm_claims SET fingerprint = token "
                "WHERE fingerprint IS NULL OR fingerprint = ''"
            )
        )
        conn.execute(text("UPDATE schedule_confirm_claims SET scope = COALESCE(scope, '')"))
        conn.execute(
            text(
                "UPDATE schedule_confirm_claims SET generation_ids = '[]' "
                "WHERE generation_ids IS NULL OR generation_ids = ''"
            )
        )
        conn.execute(text("DROP INDEX IF EXISTS uq_schedule_confirm_open_write"))
        conn.execute(
            text(
                "CREATE UNIQUE INDEX uq_schedule_confirm_open_write "
                "ON schedule_confirm_claims (user_id, action, fingerprint) "
                "WHERE status IN ('open', 'unknown')"
            )
        )
        conn.commit()


def _ensure_calendar_external_unique_index() -> None:
    """One non-empty external id per user and provider. Empty local ids stay unrestricted."""
    bind = engine if _IS_SQLITE else ddl_engine
    statement = (
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_calendar_events_external "
        "ON calendar_events (user_id, provider, external_id) "
        "WHERE external_id <> ''"
    )
    with bind.connect() as conn:
        if _IS_SQLITE:
            found = conn.execute(
                text(
                    "SELECT 1 FROM sqlite_master "
                    "WHERE type = 'table' AND name = 'calendar_events'"
                )
            ).scalar()
            if not found:
                return
        conn.execute(text(statement))
        conn.commit()


def ensure_app_role() -> None:
    """Create a non-superuser login so FORCE RLS actually applies (Postgres docs).

    Superusers always bypass RLS. Compose runtime uses omni_app; migrations use omni.
    """
    if _IS_SQLITE:
        return
    app_url = make_url(settings.database_url)
    mig_url = make_url(_MIGRATE_URL)
    if not app_url.username or app_url.username == mig_url.username:
        return
    role = app_url.username
    password = app_url.password or ""
    ident = role.replace('"', "")
    if not _ROLE_NAME.fullmatch(ident):
        raise RuntimeError(f"unsafe database role name: {ident!r}")
    dbname = (mig_url.database or "").replace('"', "")
    if not _ROLE_NAME.fullmatch(dbname):
        raise RuntimeError(f"unsafe database name: {dbname!r}")
    _ensure_app_role_body(ident, password, dbname)


def _ensure_app_role_body(ident: str, password: str, dbname: str) -> None:
    # Transaction-scoped lock: session-level pg_advisory_lock survived rollback and
    # leaked into SQLAlchemy's pool, blocking api/api2 (LockNotAvailable).
    with ddl_engine.begin() as conn:
        conn.execute(text("SET LOCAL statement_timeout = '30s'"))
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtext('omni_butler.ensure_app_role'))")
        )
        exists = conn.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :r"),
            {"r": ident},
        ).scalar()
        if not exists:
            quoted_pw = conn.execute(
                text("SELECT quote_literal(CAST(:pw AS text))"),
                {"pw": password},
            ).scalar()
            conn.exec_driver_sql(
                f'CREATE ROLE "{ident}" LOGIN PASSWORD {quoted_pw} NOSUPERUSER NOBYPASSRLS'
            )
        elif password:
            quoted_pw = conn.execute(
                text("SELECT quote_literal(CAST(:pw AS text))"),
                {"pw": password},
            ).scalar()
            conn.exec_driver_sql(
                f'ALTER ROLE "{ident}" WITH LOGIN PASSWORD {quoted_pw}'
            )
        conn.execute(text(f'GRANT CONNECT ON DATABASE "{dbname}" TO "{ident}"'))
        conn.execute(text(f'GRANT USAGE ON SCHEMA public TO "{ident}"'))
        conn.execute(
            text(f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "{ident}"')
        )
        conn.execute(
            text(f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "{ident}"')
        )
        conn.execute(
            text(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "{ident}"'
            )
        )
        conn.execute(
            text(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                f'GRANT USAGE, SELECT ON SEQUENCES TO "{ident}"'
            )
        )


def _ensure_task_image_tombstone() -> None:
    """create_all does not widen a check constraint that an earlier process created."""
    from app.models.models import TASK_IMAGE_PURGE, TaskImage

    allowed = ", ".join(repr(item) for item in TASK_IMAGE_PURGE)
    if _IS_SQLITE:
        with engine.begin() as conn:
            sql = conn.execute(
                text("SELECT sql FROM sqlite_master WHERE type='table' AND name='task_images'")
            ).scalar()
            if not sql or "tombstone" in str(sql):
                return
            conn.execute(text("ALTER TABLE task_images RENAME TO task_images_pretombstone"))
            conn.execute(text("DROP INDEX IF EXISTS ix_task_images_user_id"))
            conn.execute(text("DROP INDEX IF EXISTS ix_task_images_task_run_id"))
            TaskImage.__table__.create(conn)
            conn.execute(
                text(
                    "INSERT INTO task_images ("
                    "id, user_id, task_run_id, media_type, byte_length, sha256, "
                    "storage_key, purge_state, created_at"
                    ") SELECT "
                    "id, user_id, task_run_id, media_type, byte_length, sha256, "
                    "storage_key, purge_state, created_at "
                    "FROM task_images_pretombstone"
                )
            )
            conn.execute(text("DROP TABLE task_images_pretombstone"))
        return
    with ddl_engine.begin() as conn:
        definition = conn.execute(
            text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname = 'ck_task_images_purge'"
            )
        ).scalar()
        if definition is None or "tombstone" in str(definition):
            return
        conn.execute(text("ALTER TABLE task_images DROP CONSTRAINT ck_task_images_purge"))
        conn.execute(
            text(
                "ALTER TABLE task_images ADD CONSTRAINT ck_task_images_purge "
                f"CHECK (purge_state IN ({allowed}))"
            )
        )


def init_db():
    import app.models.models  # noqa: F401  (register mappers)

    if not _IS_SQLITE:
        ensure_app_role()
    Base.metadata.create_all(bind=ddl_engine)
    if not _IS_SQLITE:
        ensure_app_role()
    # Lightweight migrate for existing SQLite skeleton DBs
    _sqlite_add_column_if_missing("sessions", "pending_calendar", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("sessions", "context_summary", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("sessions", "context_summary_upto_message_id", "INTEGER DEFAULT 0")
    _sqlite_add_column_if_missing("sessions", "working_state", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("sessions", "doorbell", "INTEGER NOT NULL DEFAULT 0")
    _sqlite_add_column_if_missing("sessions", "loop_suspended_at", "DATETIME")
    _sqlite_add_column_if_missing("sessions", "tool_names", "TEXT NOT NULL DEFAULT ''")
    _sqlite_add_column_if_missing("session_inbox", "after_seq", "INTEGER NOT NULL DEFAULT 0")
    _sqlite_add_column_if_missing("session_inbox", "task_run_id", "INTEGER")
    _sqlite_add_column_if_missing("messages", "citations", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("messages", "reasoning", "TEXT")
    _postgres_add_column_if_missing("messages", "reasoning", "TEXT")
    _sqlite_add_column_if_missing("desktop_devices", "origin", "TEXT NOT NULL DEFAULT 'manual'")
    _postgres_add_column_if_missing("desktop_devices", "origin", "VARCHAR NOT NULL DEFAULT 'manual'")
    _sqlite_add_column_if_missing("messages", "schedule_card", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("messages", "artifact", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("messages", "feedback", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("documents", "char_count", "INTEGER DEFAULT 0")
    _sqlite_add_column_if_missing("documents", "warning", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("documents", "parser_version", "INTEGER DEFAULT 0")
    _sqlite_add_column_if_missing("documents", "stage", "TEXT DEFAULT 'pending'")
    _sqlite_add_column_if_missing("documents", "ingest_task_id", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("documents", "ingest_started_at", "DATETIME")
    _sqlite_add_column_if_missing("chunks", "kind", "TEXT DEFAULT 'text'")
    _sqlite_add_column_if_missing("chunks", "heading", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("chunks", "page", "INTEGER")
    _sqlite_add_column_if_missing("users", "password_hash", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("users", "is_active", "INTEGER DEFAULT 1")
    _sqlite_add_column_if_missing("users", "is_admin", "INTEGER DEFAULT 0")
    # Postgres: ensure auth columns exist (belt if alembic 0003 not applied to this DB)
    _postgres_add_column_if_missing("users", "password_hash", "VARCHAR")
    _postgres_add_column_if_missing("users", "is_active", "INTEGER")
    _postgres_add_column_if_missing("users", "is_admin", "INTEGER")
    # ContextManager columns (belt if alembic 0006 not applied)
    _postgres_add_column_if_missing("sessions", "context_summary", "TEXT")
    _postgres_add_column_if_missing("sessions", "context_summary_upto_message_id", "INTEGER")
    _postgres_add_column_if_missing("sessions", "working_state", "TEXT")
    _postgres_add_column_if_missing("sessions", "doorbell", "BOOLEAN NOT NULL DEFAULT false")
    _postgres_add_column_if_missing("sessions", "loop_suspended_at", "TIMESTAMP NULL")
    _postgres_add_column_if_missing("sessions", "tool_names", "TEXT NOT NULL DEFAULT ''")
    _postgres_add_column_if_missing("session_inbox", "after_seq", "INTEGER NOT NULL DEFAULT 0")
    _postgres_add_column_if_missing("session_inbox", "task_run_id", "INTEGER")
    # Calendar provider fields (belt if alembic 0007 not applied)
    _sqlite_add_column_if_missing("calendar_events", "timezone", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("calendar_events", "location", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("calendar_events", "description", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("calendar_events", "external_id", "TEXT DEFAULT ''")
    _sqlite_add_column_if_missing("calendar_events", "provider", "TEXT DEFAULT 'local'")
    _postgres_add_column_if_missing("calendar_events", "timezone", "VARCHAR")
    _postgres_add_column_if_missing("calendar_events", "location", "VARCHAR")
    _postgres_add_column_if_missing("calendar_events", "description", "TEXT")
    _postgres_add_column_if_missing("calendar_events", "external_id", "VARCHAR")
    _postgres_add_column_if_missing("calendar_events", "provider", "VARCHAR DEFAULT 'local'")
    # Partial unique index from alembic 0008. create_all does not alter an existing table.
    _ensure_calendar_external_unique_index()
    _ensure_schedule_confirm_fingerprint()
    _ensure_task_image_tombstone()
    _sqlite_add_column_if_missing("task_runs", "kind", "TEXT NOT NULL DEFAULT 'turn'")
    _sqlite_add_column_if_missing("task_runs", "goal", "TEXT NOT NULL DEFAULT ''")
    _sqlite_add_column_if_missing("task_runs", "web_constraint", "TEXT NOT NULL DEFAULT 'allow'")
    _sqlite_add_column_if_missing("task_runs", "web_constraint_message_id", "INTEGER")
    _sqlite_add_column_if_missing("task_runs", "intent_version", "INTEGER NOT NULL DEFAULT 1")
    _sqlite_add_column_if_missing("task_runs", "last_progress_at", "DATETIME")
    _sqlite_add_column_if_missing("task_runs", "observed_progress_at", "DATETIME")
    _sqlite_add_column_if_missing("task_runs", "notice_progress_at", "DATETIME")
    _sqlite_add_column_if_missing("task_runs", "dispatch_token", "TEXT")
    _sqlite_add_column_if_missing("task_runs", "dispatch_epoch", "INTEGER NOT NULL DEFAULT 0")
    _sqlite_add_column_if_missing("task_runs", "dispatch_until", "DATETIME")
    _sqlite_add_column_if_missing("task_runs", "exec_token", "TEXT")
    _sqlite_add_column_if_missing("task_runs", "exec_epoch", "INTEGER NOT NULL DEFAULT 0")
    _sqlite_add_column_if_missing("task_runs", "hold_until", "DATETIME")
    _sqlite_add_column_if_missing(
        "task_runs", "continuation_due", "INTEGER NOT NULL DEFAULT 0"
    )
    _sqlite_add_column_if_missing(
        "schedule_confirm_claims", "intent_version", "INTEGER NOT NULL DEFAULT 1"
    )
    _sqlite_add_column_if_missing("schedule_confirm_claims", "armed_at", "DATETIME")
    _sqlite_add_column_if_missing("schedule_confirm_claims", "confirm_until", "DATETIME")
    _sqlite_add_column_if_missing("schedule_confirm_claims", "device_id", "INTEGER")
    _sqlite_add_column_if_missing("schedule_confirm_claims", "payload_json", "TEXT")
    _sqlite_add_column_if_missing("schedule_confirm_claims", "result_text", "TEXT")
    _sqlite_add_column_if_missing("task_runs", "effect_ack_at", "DATETIME")
    _sqlite_add_column_if_missing("tool_calls", "owner_token", "TEXT")
    _sqlite_add_column_if_missing("tool_calls", "attempt", "INTEGER")
    _sqlite_add_column_if_missing("tool_calls", "unresolved_at", "DATETIME")
    _postgres_add_column_if_missing("task_runs", "kind", "VARCHAR NOT NULL DEFAULT 'turn'")
    _postgres_add_column_if_missing("task_runs", "goal", "TEXT NOT NULL DEFAULT ''")
    _postgres_add_column_if_missing(
        "task_runs", "web_constraint", "VARCHAR NOT NULL DEFAULT 'allow'"
    )
    _postgres_add_column_if_missing("task_runs", "web_constraint_message_id", "INTEGER")
    _postgres_add_column_if_missing("task_runs", "intent_version", "INTEGER NOT NULL DEFAULT 1")
    _postgres_add_column_if_missing("task_runs", "last_progress_at", "TIMESTAMP")
    _postgres_add_column_if_missing("task_runs", "observed_progress_at", "TIMESTAMP")
    _postgres_add_column_if_missing("task_runs", "notice_progress_at", "TIMESTAMP")
    _postgres_add_column_if_missing("task_runs", "dispatch_token", "VARCHAR")
    _postgres_add_column_if_missing("task_runs", "dispatch_epoch", "INTEGER NOT NULL DEFAULT 0")
    _postgres_add_column_if_missing("task_runs", "dispatch_until", "TIMESTAMP")
    _postgres_add_column_if_missing("task_runs", "exec_token", "VARCHAR")
    _postgres_add_column_if_missing("task_runs", "exec_epoch", "INTEGER NOT NULL DEFAULT 0")
    _postgres_add_column_if_missing("task_runs", "hold_until", "TIMESTAMP")
    _postgres_add_column_if_missing(
        "task_runs", "continuation_due", "BOOLEAN NOT NULL DEFAULT false"
    )
    _postgres_add_column_if_missing(
        "schedule_confirm_claims", "intent_version", "INTEGER NOT NULL DEFAULT 1"
    )
    _postgres_add_column_if_missing("schedule_confirm_claims", "armed_at", "TIMESTAMP")
    _postgres_add_column_if_missing("schedule_confirm_claims", "confirm_until", "TIMESTAMP")
    _postgres_add_column_if_missing("schedule_confirm_claims", "device_id", "INTEGER")
    _postgres_add_column_if_missing("schedule_confirm_claims", "payload_json", "TEXT")
    _postgres_add_column_if_missing("schedule_confirm_claims", "result_text", "TEXT")
    _postgres_add_column_if_missing("task_runs", "effect_ack_at", "TIMESTAMP")
    _postgres_add_column_if_missing("tool_calls", "owner_token", "VARCHAR")
    _postgres_add_column_if_missing("tool_calls", "attempt", "INTEGER")
    _postgres_add_column_if_missing("tool_calls", "unresolved_at", "TIMESTAMP")
    _ensure_one_open_loop_index()
