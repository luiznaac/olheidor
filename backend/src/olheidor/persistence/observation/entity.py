"""ORM entities for the observation store (ADR 0001, ADR 0002).

The store is attribute-based: `attribute` declares a fact once with its type,
unit and label; `coverage` says which source supplies it; `entity` is keyed by
the source's own id; `observation`/`observation_value` keep every read and
`entity_value` the current typed value per entity and attribute.

`watch_revision` snapshots a watch's definition (name, concern) and owns its
`criterion` and `trigger` rows; `subscription` is a watch-source pair carrying
the scan clock, baseline and retirement; `scan` is one read attempt.

The schema contract is `alembic/versions/0001_baseline.py`;
`tests/integration/test_migrations.py` keeps these entities and that migration
from drifting.
"""

from __future__ import annotations

import datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from olheidor.persistence.configuration.base import Base

_TIMESTAMP = mysql.DATETIME(fsp=6)
_BIGINT = sa.BigInteger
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


class SourceEntity(Base):
    __tablename__ = "source"

    id: Mapped[int] = mapped_column(_BIGINT, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    name: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    platform: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(_TIMESTAMP, nullable=False)

    __table_args__ = (sa.UniqueConstraint("slug", name="uq_source_slug"),)


class AttributeEntity(Base):
    __tablename__ = "attribute"

    id: Mapped[int] = mapped_column(_BIGINT, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    label: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    value_type: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    unit: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)

    __table_args__ = (
        sa.UniqueConstraint("code", name="uq_attribute_code"),
        sa.CheckConstraint(
            "value_type IN ('money', 'area', 'integer', 'text', 'enum')",
            name="ck_attribute_value_type",
        ),
    )


class CoverageEntity(Base):
    __tablename__ = "coverage"

    source_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("source.id", name="fk_coverage_source", ondelete="CASCADE"),
        primary_key=True,
    )
    attribute_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("attribute.id", name="fk_coverage_attribute", ondelete="CASCADE"),
        primary_key=True,
    )

    __table_args__ = (sa.Index("ix_coverage_attribute_id", "attribute_id"),)


class EntityEntity(Base):
    __tablename__ = "entity"

    id: Mapped[int] = mapped_column(_BIGINT, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("source.id", name="fk_entity_source", ondelete="CASCADE"),
        nullable=False,
    )
    source_entity_id: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    url: Mapped[str] = mapped_column(sa.String(1024), nullable=False)
    title: Mapped[str] = mapped_column(sa.String(1024), nullable=False)
    first_seen_at: Mapped[datetime.datetime] = mapped_column(_TIMESTAMP, nullable=False)
    last_seen_at: Mapped[datetime.datetime] = mapped_column(_TIMESTAMP, nullable=False)

    __table_args__ = (
        sa.UniqueConstraint("source_id", "source_entity_id", name="uq_entity_source_entity"),
        sa.Index("ix_entity_last_seen_at", "last_seen_at"),
    )


class WatchEntity(Base):
    __tablename__ = "watch"

    id: Mapped[int] = mapped_column(_BIGINT, primary_key=True, autoincrement=True)
    paused: Mapped[bool] = mapped_column(_BOOL, nullable=False, server_default=sa.text("0"))
    created_at: Mapped[datetime.datetime] = mapped_column(_TIMESTAMP, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(_TIMESTAMP, nullable=False)


class WatchRevisionEntity(Base):
    __tablename__ = "watch_revision"

    id: Mapped[int] = mapped_column(_BIGINT, primary_key=True, autoincrement=True)
    watch_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("watch.id", name="fk_watch_revision_watch", ondelete="CASCADE"),
        nullable=False,
    )
    revision: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    name: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    concern: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(_TIMESTAMP, nullable=False)

    __table_args__ = (sa.UniqueConstraint("watch_id", "revision", name="uq_watch_revision_watch_revision"),)


class CriterionEntity(Base):
    __tablename__ = "criterion"

    id: Mapped[int] = mapped_column(_BIGINT, primary_key=True, autoincrement=True)
    watch_revision_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("watch_revision.id", name="fk_criterion_watch_revision", ondelete="CASCADE"),
        nullable=False,
    )
    attribute_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("attribute.id", name="fk_criterion_attribute", ondelete="CASCADE"),
        nullable=False,
    )
    operator: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    money_value: Mapped[Decimal | None] = mapped_column(_MONEY, nullable=True)
    area_value: Mapped[Decimal | None] = mapped_column(_AREA, nullable=True)
    integer_value: Mapped[int | None] = mapped_column(_BIGINT, nullable=True)
    text_value: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    enum_value: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)

    __table_args__ = (
        sa.Index("ix_criterion_watch_revision_id", "watch_revision_id"),
        sa.Index("ix_criterion_attribute_id", "attribute_id"),
        sa.CheckConstraint("operator IN ('eq', 'ne', 'lt', 'lte', 'gt', 'gte')", name="ck_criterion_operator"),
        sa.CheckConstraint(_ONE_TYPED_VALUE, name="ck_criterion_one_typed_value"),
    )


class TriggerEntity(Base):
    __tablename__ = "trigger"

    id: Mapped[int] = mapped_column(_BIGINT, primary_key=True, autoincrement=True)
    watch_revision_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("watch_revision.id", name="fk_trigger_watch_revision", ondelete="CASCADE"),
        nullable=False,
    )
    attribute_id: Mapped[int | None] = mapped_column(
        _BIGINT,
        sa.ForeignKey("attribute.id", name="fk_trigger_attribute", ondelete="CASCADE"),
        nullable=True,
    )
    trigger_type: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    percent_threshold: Mapped[Decimal | None] = mapped_column(_PERCENT, nullable=True)
    money_value: Mapped[Decimal | None] = mapped_column(_MONEY, nullable=True)
    area_value: Mapped[Decimal | None] = mapped_column(_AREA, nullable=True)
    integer_value: Mapped[int | None] = mapped_column(_BIGINT, nullable=True)
    text_value: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    enum_value: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)

    __table_args__ = (
        sa.Index("ix_trigger_watch_revision_id", "watch_revision_id"),
        sa.Index("ix_trigger_attribute_id", "attribute_id"),
        sa.CheckConstraint("trigger_type IN ('new', 'drop', 'below')", name="ck_trigger_type"),
        sa.CheckConstraint(_TRIGGER_ATTRIBUTE_CHECK, name="ck_trigger_attribute"),
        sa.CheckConstraint(_TRIGGER_THRESHOLD_CHECK, name="ck_trigger_threshold"),
    )


class SubscriptionEntity(Base):
    __tablename__ = "subscription"

    id: Mapped[int] = mapped_column(_BIGINT, primary_key=True, autoincrement=True)
    watch_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("watch.id", name="fk_subscription_watch", ondelete="CASCADE"),
        nullable=False,
    )
    source_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("source.id", name="fk_subscription_source", ondelete="CASCADE"),
        nullable=False,
    )
    next_scan_at: Mapped[datetime.datetime] = mapped_column(_TIMESTAMP, nullable=False)
    baseline_observation_id: Mapped[int | None] = mapped_column(
        _BIGINT,
        sa.ForeignKey(
            "observation.id",
            name="fk_subscription_baseline_observation",
            ondelete="SET NULL",
            use_alter=True,
        ),
        nullable=True,
    )
    retired_at: Mapped[datetime.datetime | None] = mapped_column(_TIMESTAMP, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(_TIMESTAMP, nullable=False)

    __table_args__ = (
        sa.UniqueConstraint("watch_id", "source_id", name="uq_subscription_watch_source"),
        sa.Index("ix_subscription_source_id", "source_id"),
        sa.Index("ix_subscription_next_scan_at", "next_scan_at"),
        sa.Index("ix_subscription_baseline_observation_id", "baseline_observation_id"),
    )


class ScanEntity(Base):
    __tablename__ = "scan"

    id: Mapped[int] = mapped_column(_BIGINT, primary_key=True, autoincrement=True)
    subscription_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("subscription.id", name="fk_scan_subscription", ondelete="CASCADE"),
        nullable=False,
    )
    started_at: Mapped[datetime.datetime] = mapped_column(_TIMESTAMP, nullable=False)
    finished_at: Mapped[datetime.datetime | None] = mapped_column(_TIMESTAMP, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    status: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    coverage: Mapped[str | None] = mapped_column(sa.String(16), nullable=True)
    hit_count: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default=sa.text("0"))
    error_message: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    __table_args__ = (
        sa.Index("ix_scan_subscription_status_started", "subscription_id", "status", "started_at"),
        sa.CheckConstraint("status IN ('RUNNING', 'SUCCESS', 'FAILURE')", name="ck_scan_status"),
        sa.CheckConstraint("coverage IS NULL OR coverage IN ('COMPLETE', 'PARTIAL')", name="ck_scan_coverage"),
    )


class ObservationEntity(Base):
    __tablename__ = "observation"

    id: Mapped[int] = mapped_column(_BIGINT, primary_key=True, autoincrement=True)
    scan_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("scan.id", name="fk_observation_scan", ondelete="CASCADE"),
        nullable=False,
    )
    entity_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("entity.id", name="fk_observation_entity", ondelete="CASCADE"),
        nullable=False,
    )
    observed_at: Mapped[datetime.datetime] = mapped_column(_TIMESTAMP, nullable=False)
    is_suspect: Mapped[bool] = mapped_column(_BOOL, nullable=False, server_default=sa.text("0"))

    __table_args__ = (
        sa.UniqueConstraint("scan_id", "entity_id", name="uq_observation_scan_entity"),
        sa.Index("ix_observation_entity_history", "entity_id", "is_suspect", "observed_at"),
    )


class ObservationValueEntity(Base):
    __tablename__ = "observation_value"

    observation_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("observation.id", name="fk_observation_value_observation", ondelete="CASCADE"),
        primary_key=True,
    )
    attribute_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("attribute.id", name="fk_observation_value_attribute", ondelete="CASCADE"),
        primary_key=True,
    )
    money_value: Mapped[Decimal | None] = mapped_column(_MONEY, nullable=True)
    area_value: Mapped[Decimal | None] = mapped_column(_AREA, nullable=True)
    integer_value: Mapped[int | None] = mapped_column(_BIGINT, nullable=True)
    text_value: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    enum_value: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)

    __table_args__ = (
        sa.Index("ix_observation_value_attribute_id", "attribute_id"),
        sa.CheckConstraint(_ONE_TYPED_VALUE, name="ck_observation_value_one_typed_value"),
    )


class EntityValueEntity(Base):
    __tablename__ = "entity_value"

    entity_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("entity.id", name="fk_entity_value_entity", ondelete="CASCADE"),
        primary_key=True,
    )
    attribute_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("attribute.id", name="fk_entity_value_attribute", ondelete="CASCADE"),
        primary_key=True,
    )
    observation_id: Mapped[int] = mapped_column(
        _BIGINT,
        sa.ForeignKey("observation.id", name="fk_entity_value_observation", ondelete="CASCADE"),
        nullable=False,
    )
    money_value: Mapped[Decimal | None] = mapped_column(_MONEY, nullable=True)
    area_value: Mapped[Decimal | None] = mapped_column(_AREA, nullable=True)
    integer_value: Mapped[int | None] = mapped_column(_BIGINT, nullable=True)
    text_value: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    enum_value: Mapped[str | None] = mapped_column(sa.String(255), nullable=True)
    updated_at: Mapped[datetime.datetime] = mapped_column(_TIMESTAMP, nullable=False)

    __table_args__ = (
        sa.Index("ix_entity_value_attribute_id", "attribute_id"),
        sa.Index("ix_entity_value_observation_id", "observation_id"),
        sa.CheckConstraint(_ONE_TYPED_VALUE, name="ck_entity_value_one_typed_value"),
    )
