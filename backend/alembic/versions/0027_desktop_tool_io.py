from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from app.models.models import DESKTOP_WORK_STATUSES, TOOL_CALL_STATES

revision = "0027_desktop_tool_io"
down_revision = "0026_call_owner"
branch_labels = None
depends_on = None

_TENANT = "nullif(current_setting('app.current_user_id', true), '')::int"
_WORK = "desktop_work_items"
_STATE_SQL = "state IN ({})".format(", ".join(repr(item) for item in TOOL_CALL_STATES))
_WORK_SQL = "status IN ({})".format(", ".join(repr(item) for item in DESKTOP_WORK_STATUSES))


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


def _replace_call_state(sql: str) -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE tool_calls DROP CONSTRAINT IF EXISTS ck_tool_calls_state")
        op.create_check_constraint("ck_tool_calls_state", "tool_calls", sql)
        return
    with op.batch_alter_table("tool_calls") as batch:
        batch.drop_constraint("ck_tool_calls_state", type_="check")
        batch.create_check_constraint("ck_tool_calls_state", sql)


def upgrade() -> None:
    op.add_column("schedule_confirm_claims", sa.Column("device_id", sa.Integer(), nullable=True))
    op.add_column("schedule_confirm_claims", sa.Column("payload_json", sa.Text(), nullable=True))
    op.add_column("schedule_confirm_claims", sa.Column("result_text", sa.Text(), nullable=True))
    _replace_call_state(_STATE_SQL)
    op.create_table(
        _WORK,
        sa.Column("request_id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("desktop_devices.id"), nullable=True),
        sa.Column("task_run_id", sa.Integer(), sa.ForeignKey("task_runs.id"), nullable=False),
        sa.Column("tool_call_pk", sa.Integer(), sa.ForeignKey("tool_calls.id"), nullable=False),
        sa.Column("tool_call_id", sa.String(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("result_text", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("claimed_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(_WORK_SQL, name="ck_desktop_work_items_status"),
        sa.UniqueConstraint("tool_call_pk", name="uq_desktop_work_items_tool_call"),
    )
    op.create_index("ix_desktop_work_items_user_id", _WORK, ["user_id"])
    op.create_index("ix_desktop_work_items_task_run_id", _WORK, ["task_run_id"])
    op.create_index("ix_desktop_work_items_user_status", _WORK, ["user_id", "status"])
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        _enable_rls(_WORK)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        _disable_rls(_WORK)
    op.drop_index("ix_desktop_work_items_user_status", table_name=_WORK)
    op.drop_index("ix_desktop_work_items_task_run_id", table_name=_WORK)
    op.drop_index("ix_desktop_work_items_user_id", table_name=_WORK)
    op.drop_table(_WORK)
    op.drop_column("schedule_confirm_claims", "result_text")
    op.drop_column("schedule_confirm_claims", "payload_json")
    op.drop_column("schedule_confirm_claims", "device_id")
    previous = "state IN ({})".format(
        ", ".join(repr(item) for item in TOOL_CALL_STATES if item != "awaiting_desktop")
    )
    _replace_call_state(previous)
