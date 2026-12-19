from __future__ import annotations

from alembic import op

from app.core.db import close_extra_open_loops

revision = "0030_one_open_loop_per_session"
down_revision = "0029_session_inbox_doorbell"
branch_labels = None
depends_on = None

_INDEX = (
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_task_runs_one_open_loop "
    "ON task_runs (session_id) "
    "WHERE kind = 'job' AND status IN ('running', 'waiting_person', 'waiting_resource')"
)


def upgrade() -> None:
    bind = op.get_bind()
    close_extra_open_loops(bind)
    op.execute(_INDEX)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_task_runs_one_open_loop")
