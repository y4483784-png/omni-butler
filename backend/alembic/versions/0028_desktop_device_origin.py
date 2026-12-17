from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0028_desktop_device_origin"
down_revision = "0027_desktop_tool_io"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "desktop_devices",
        sa.Column("origin", sa.String(), nullable=False, server_default="manual"),
    )


def downgrade() -> None:
    op.drop_column("desktop_devices", "origin")
