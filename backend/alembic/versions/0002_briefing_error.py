"""briefing error rows

Revision ID: 0002_briefing_error
Revises: 0001_baseline
Create Date: 2026-12-28 00:00:00.000000

One row per failed briefing POST: the watch, the derived X-Request-ID and the failure detail.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = "0002_briefing_error"
down_revision: str | Sequence[str] | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE_OPTIONS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
}
_TIMESTAMP = mysql.DATETIME(fsp=6)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "briefing_error",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("watch_id", sa.BigInteger(), nullable=False),
        sa.Column("request_id", sa.String(128), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=False),
        sa.Column("created_at", _TIMESTAMP, nullable=False),
        sa.ForeignKeyConstraint(["watch_id"], ["watch.id"], name="fk_briefing_error_watch", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_briefing_error_watch_id", "briefing_error", ["watch_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_briefing_error_watch_id", table_name="briefing_error")
    op.drop_table("briefing_error")
