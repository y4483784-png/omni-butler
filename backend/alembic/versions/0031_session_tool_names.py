from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0031_session_tool_names"
down_revision = "0030_one_open_loop_per_session"
branch_labels = None
depends_on = None


def _session_columns() -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return {column["name"] for column in inspector.get_columns("sessions")}


def upgrade() -> None:
    existing = _session_columns()
    if "tool_names" not in existing:
        op.add_column(
            "sessions",
            sa.Column("tool_names", sa.Text(), nullable=False, server_default=""),
        )


def downgrade() -> None:
    existing = _session_columns()
    if "tool_names" in existing:
        op.drop_column("sessions", "tool_names")
