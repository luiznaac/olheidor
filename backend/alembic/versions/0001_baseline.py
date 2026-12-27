"""observation store baseline schema

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-27 00:00:00.000000

The initial schema: the attribute-based observation store (ADR 0001, ADR 0002). Price is an
attribute like any other; typed value columns live on `observation_value`, `entity_value`,
`criterion` and `trigger`; `entity` is keyed by `(source_id, source_entity_id)`.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = "0001_baseline"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE_OPTIONS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
}
_TIMESTAMP = mysql.DATETIME(fsp=6)
_BOOL = mysql.TINYINT(display_width=1)
_MONEY = sa.Numeric(14, 2)
_AREA = sa.Numeric(12, 2)
_PERCENT = sa.Numeric(6, 2)
_TYPED_VALUE_SUM = (
    "(money_value IS NOT NULL) + (area_value IS NOT NULL) + (integer_value IS NOT NULL) "
    "+ (text_value IS NOT NULL) + (enum_value IS NOT NULL)"
)
_ONE_TYPED_VALUE = f"({_TYPED_VALUE_SUM}) = 1"
_TRIGGER_ATTRIBUTE_CHECK = (
    "(trigger_type = 'new' AND attribute_id IS NULL) OR (trigger_type <> 'new' AND attribute_id IS NOT NULL)"
)
_TRIGGER_THRESHOLD_CHECK = (
    f"(trigger_type = 'new' AND percent_threshold IS NULL AND ({_TYPED_VALUE_SUM}) = 0) "
    f"OR (trigger_type = 'below' AND percent_threshold IS NULL AND ({_TYPED_VALUE_SUM}) = 1) "
    f"OR (trigger_type = 'drop' AND ((percent_threshold IS NOT NULL) + ({_TYPED_VALUE_SUM})) = 1)"
)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "source",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("slug", sa.String(64), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("platform", sa.String(64), nullable=False),
        sa.Column("created_at", _TIMESTAMP, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", name="uq_source_slug"),
        **_TABLE_OPTIONS,
    )

    op.create_table(
        "attribute",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("value_type", sa.String(16), nullable=False),
        sa.Column("unit", sa.String(32), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name="uq_attribute_code"),
        sa.CheckConstraint(
            "value_type IN ('money', 'area', 'integer', 'text', 'enum')",
            name="ck_attribute_value_type",
        ),
        **_TABLE_OPTIONS,
    )

    op.create_table(
        "coverage",
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.Column("attribute_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["source.id"],
            name="fk_coverage_source",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["attribute_id"],
            ["attribute.id"],
            name="fk_coverage_attribute",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("source_id", "attribute_id"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_coverage_attribute_id", "coverage", ["attribute_id"])

    op.create_table(
        "entity",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.Column("source_entity_id", sa.String(255), nullable=False),
        sa.Column("url", sa.String(1024), nullable=False),
        sa.Column("title", sa.String(1024), nullable=False),
        sa.Column("first_seen_at", _TIMESTAMP, nullable=False),
        sa.Column("last_seen_at", _TIMESTAMP, nullable=False),
        sa.ForeignKeyConstraint(["source_id"], ["source.id"], name="fk_entity_source", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_id", "source_entity_id", name="uq_entity_source_entity"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_entity_last_seen_at", "entity", ["last_seen_at"])

    op.create_table(
        "watch",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("paused", _BOOL, nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", _TIMESTAMP, nullable=False),
        sa.Column("updated_at", _TIMESTAMP, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **_TABLE_OPTIONS,
    )

    op.create_table(
        "watch_revision",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("watch_id", sa.BigInteger(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("concern", sa.String(64), nullable=False),
        sa.Column("created_at", _TIMESTAMP, nullable=False),
        sa.ForeignKeyConstraint(["watch_id"], ["watch.id"], name="fk_watch_revision_watch", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("watch_id", "revision", name="uq_watch_revision_watch_revision"),
        **_TABLE_OPTIONS,
    )

    op.create_table(
        "criterion",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("watch_revision_id", sa.BigInteger(), nullable=False),
        sa.Column("attribute_id", sa.BigInteger(), nullable=False),
        sa.Column("operator", sa.String(16), nullable=False),
        sa.Column("money_value", _MONEY, nullable=True),
        sa.Column("area_value", _AREA, nullable=True),
        sa.Column("integer_value", sa.BigInteger(), nullable=True),
        sa.Column("text_value", sa.Text(), nullable=True),
        sa.Column("enum_value", sa.String(255), nullable=True),
        sa.ForeignKeyConstraint(
            ["watch_revision_id"],
            ["watch_revision.id"],
            name="fk_criterion_watch_revision",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["attribute_id"],
            ["attribute.id"],
            name="fk_criterion_attribute",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("operator IN ('eq', 'ne', 'lt', 'lte', 'gt', 'gte')", name="ck_criterion_operator"),
        sa.CheckConstraint(_ONE_TYPED_VALUE, name="ck_criterion_one_typed_value"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_criterion_watch_revision_id", "criterion", ["watch_revision_id"])
    op.create_index("ix_criterion_attribute_id", "criterion", ["attribute_id"])

    op.create_table(
        "trigger",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("watch_revision_id", sa.BigInteger(), nullable=False),
        sa.Column("attribute_id", sa.BigInteger(), nullable=True),
        sa.Column("trigger_type", sa.String(16), nullable=False),
        sa.Column("percent_threshold", _PERCENT, nullable=True),
        sa.Column("money_value", _MONEY, nullable=True),
        sa.Column("area_value", _AREA, nullable=True),
        sa.Column("integer_value", sa.BigInteger(), nullable=True),
        sa.Column("text_value", sa.Text(), nullable=True),
        sa.Column("enum_value", sa.String(255), nullable=True),
        sa.ForeignKeyConstraint(
            ["watch_revision_id"],
            ["watch_revision.id"],
            name="fk_trigger_watch_revision",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["attribute_id"],
            ["attribute.id"],
            name="fk_trigger_attribute",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("trigger_type IN ('new', 'drop', 'below')", name="ck_trigger_type"),
        sa.CheckConstraint(_TRIGGER_ATTRIBUTE_CHECK, name="ck_trigger_attribute"),
        sa.CheckConstraint(_TRIGGER_THRESHOLD_CHECK, name="ck_trigger_threshold"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_trigger_watch_revision_id", "trigger", ["watch_revision_id"])
    op.create_index("ix_trigger_attribute_id", "trigger", ["attribute_id"])

    op.create_table(
        "subscription",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("watch_id", sa.BigInteger(), nullable=False),
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.Column("next_scan_at", _TIMESTAMP, nullable=False),
        sa.Column("baseline_observation_id", sa.BigInteger(), nullable=True),
        sa.Column("retired_at", _TIMESTAMP, nullable=True),
        sa.Column("created_at", _TIMESTAMP, nullable=False),
        sa.ForeignKeyConstraint(["watch_id"], ["watch.id"], name="fk_subscription_watch", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["source.id"], name="fk_subscription_source", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("watch_id", "source_id", name="uq_subscription_watch_source"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_subscription_source_id", "subscription", ["source_id"])
    op.create_index("ix_subscription_next_scan_at", "subscription", ["next_scan_at"])
    op.create_index("ix_subscription_baseline_observation_id", "subscription", ["baseline_observation_id"])

    op.create_table(
        "scan",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("subscription_id", sa.BigInteger(), nullable=False),
        sa.Column("started_at", _TIMESTAMP, nullable=False),
        sa.Column("finished_at", _TIMESTAMP, nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("coverage", sa.String(16), nullable=True),
        sa.Column("hit_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["subscription.id"],
            name="fk_scan_subscription",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("status IN ('RUNNING', 'SUCCESS', 'FAILURE')", name="ck_scan_status"),
        sa.CheckConstraint(
            "coverage IS NULL OR coverage IN ('COMPLETE', 'PARTIAL')",
            name="ck_scan_coverage",
        ),
        **_TABLE_OPTIONS,
    )
    op.create_index(
        "ix_scan_subscription_status_started",
        "scan",
        ["subscription_id", "status", "started_at"],
    )

    op.create_table(
        "observation",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("scan_id", sa.BigInteger(), nullable=False),
        sa.Column("entity_id", sa.BigInteger(), nullable=False),
        sa.Column("observed_at", _TIMESTAMP, nullable=False),
        sa.Column("is_suspect", _BOOL, nullable=False, server_default=sa.text("0")),
        sa.ForeignKeyConstraint(["scan_id"], ["scan.id"], name="fk_observation_scan", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["entity_id"], ["entity.id"], name="fk_observation_entity", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scan_id", "entity_id", name="uq_observation_scan_entity"),
        **_TABLE_OPTIONS,
    )
    op.create_index(
        "ix_observation_entity_history",
        "observation",
        ["entity_id", "is_suspect", "observed_at"],
    )

    op.create_table(
        "observation_value",
        sa.Column("observation_id", sa.BigInteger(), nullable=False),
        sa.Column("attribute_id", sa.BigInteger(), nullable=False),
        sa.Column("money_value", _MONEY, nullable=True),
        sa.Column("area_value", _AREA, nullable=True),
        sa.Column("integer_value", sa.BigInteger(), nullable=True),
        sa.Column("text_value", sa.Text(), nullable=True),
        sa.Column("enum_value", sa.String(255), nullable=True),
        sa.ForeignKeyConstraint(
            ["observation_id"],
            ["observation.id"],
            name="fk_observation_value_observation",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["attribute_id"],
            ["attribute.id"],
            name="fk_observation_value_attribute",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("observation_id", "attribute_id"),
        sa.CheckConstraint(_ONE_TYPED_VALUE, name="ck_observation_value_one_typed_value"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_observation_value_attribute_id", "observation_value", ["attribute_id"])

    op.create_table(
        "entity_value",
        sa.Column("entity_id", sa.BigInteger(), nullable=False),
        sa.Column("attribute_id", sa.BigInteger(), nullable=False),
        sa.Column("observation_id", sa.BigInteger(), nullable=False),
        sa.Column("money_value", _MONEY, nullable=True),
        sa.Column("area_value", _AREA, nullable=True),
        sa.Column("integer_value", sa.BigInteger(), nullable=True),
        sa.Column("text_value", sa.Text(), nullable=True),
        sa.Column("enum_value", sa.String(255), nullable=True),
        sa.Column("updated_at", _TIMESTAMP, nullable=False),
        sa.ForeignKeyConstraint(["entity_id"], ["entity.id"], name="fk_entity_value_entity", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["attribute_id"],
            ["attribute.id"],
            name="fk_entity_value_attribute",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["observation_id"],
            ["observation.id"],
            name="fk_entity_value_observation",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("entity_id", "attribute_id"),
        sa.CheckConstraint(_ONE_TYPED_VALUE, name="ck_entity_value_one_typed_value"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_entity_value_attribute_id", "entity_value", ["attribute_id"])
    op.create_index("ix_entity_value_observation_id", "entity_value", ["observation_id"])

    op.create_foreign_key(
        "fk_subscription_baseline_observation",
        "subscription",
        "observation",
        ["baseline_observation_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("fk_subscription_baseline_observation", "subscription", type_="foreignkey")
    op.drop_index("ix_entity_value_observation_id", table_name="entity_value")
    op.drop_index("ix_entity_value_attribute_id", table_name="entity_value")
    op.drop_table("entity_value")
    op.drop_index("ix_observation_value_attribute_id", table_name="observation_value")
    op.drop_table("observation_value")
    op.drop_index("ix_observation_entity_history", table_name="observation")
    op.drop_table("observation")
    op.drop_index("ix_scan_subscription_status_started", table_name="scan")
    op.drop_table("scan")
    op.drop_index("ix_subscription_baseline_observation_id", table_name="subscription")
    op.drop_index("ix_subscription_next_scan_at", table_name="subscription")
    op.drop_index("ix_subscription_source_id", table_name="subscription")
    op.drop_table("subscription")
    op.drop_index("ix_trigger_attribute_id", table_name="trigger")
    op.drop_index("ix_trigger_watch_revision_id", table_name="trigger")
    op.drop_table("trigger")
    op.drop_index("ix_criterion_attribute_id", table_name="criterion")
    op.drop_index("ix_criterion_watch_revision_id", table_name="criterion")
    op.drop_table("criterion")
    op.drop_table("watch_revision")
    op.drop_table("watch")
    op.drop_index("ix_entity_last_seen_at", table_name="entity")
    op.drop_table("entity")
    op.drop_index("ix_coverage_attribute_id", table_name="coverage")
    op.drop_table("coverage")
    op.drop_table("attribute")
    op.drop_table("source")
