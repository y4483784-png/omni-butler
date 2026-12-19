from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0029_session_inbox_doorbell"
down_revision = "0028_desktop_device_origin"
branch_labels = None
depends_on = None

_TENANT = "nullif(current_setting('app.current_user_id', true), '')::int"
_INBOX = "session_inbox"
_KIND_SQL = "kind IN ('steer', 'followup')"
_STATUS_SQL = "status IN ('pending', 'promoted', 'consumed', 'cancelled', 'refused')"


def _enable_rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"DROP POLICY IF EXISTS {table}_tenant ON {table}")
    op.execute(
        f"""
        CREATE POLICY {table}_tenant ON {table}
        USING (user_id = {_TENANT})
        WITH CHECK (user_id = {_TENANT})
        """
    )


def _disable_rls(table: str) -> None:
    op.execute(f"DROP POLICY IF EXISTS {table}_tenant ON {table}")
    op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    session_cols = {column["name"] for column in inspector.get_columns("sessions")}
    if "doorbell" not in session_cols:
        op.add_column(
            "sessions",
            sa.Column("doorbell", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if "loop_suspended_at" not in session_cols:
        op.add_column(
            "sessions",
            sa.Column("loop_suspended_at", sa.DateTime(), nullable=True),
        )
    present = set(inspector.get_table_names())
    if _INBOX not in present:
        op.create_table(
            _INBOX,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("session_id", sa.Integer(), sa.ForeignKey("sessions.id"), nullable=False),
            sa.Column("message_id", sa.Integer(), sa.ForeignKey("messages.id"), nullable=True),
            sa.Column("kind", sa.String(), nullable=False),
            sa.Column("text", sa.Text(), nullable=False, server_default=""),
            sa.Column("status", sa.String(), nullable=False),
            sa.Column("receipt", sa.String(), nullable=False, server_default=""),
            sa.Column("enqueued_seq", sa.Integer(), nullable=False),
            sa.Column("after_seq", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("task_run_id", sa.Integer(), sa.ForeignKey("task_runs.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.CheckConstraint(_KIND_SQL, name="ck_session_inbox_kind"),
            sa.CheckConstraint(_STATUS_SQL, name="ck_session_inbox_status"),
            sa.UniqueConstraint("session_id", "enqueued_seq", name="uq_session_inbox_session_seq"),
            sa.Index(f"ix_{_INBOX}_user_id", "user_id"),
            sa.Index(f"ix_{_INBOX}_session_id", "session_id"),
            sa.Index("ix_session_inbox_session_kind_seq", "session_id", "kind", "enqueued_seq"),
            sa.Index(f"ix_{_INBOX}_task_run_id", "task_run_id"),
        )
    else:
        inspector = sa.inspect(bind)
        inbox_cols = {column["name"] for column in inspector.get_columns(_INBOX)}
        if "task_run_id" not in inbox_cols:
            op.add_column(
                _INBOX,
                sa.Column("task_run_id", sa.Integer(), nullable=True),
            )
    if bind.dialect.name != "postgresql":
        return
    inspector = sa.inspect(bind)
    present = set(inspector.get_table_names())
    if _INBOX in present:
        _enable_rls(_INBOX)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    present = set(inspector.get_table_names())
    if bind.dialect.name == "postgresql" and _INBOX in present:
        _disable_rls(_INBOX)
    if _INBOX in present:
        op.drop_table(_INBOX)
    session_cols = {column["name"] for column in inspector.get_columns("sessions")}
    if "loop_suspended_at" in session_cols:
        op.drop_column("sessions", "loop_suspended_at")
    if "doorbell" in session_cols:
        op.drop_column("sessions", "doorbell")
