"""ORM entity for failed briefing deliveries."""

from __future__ import annotations

import datetime

import sqlalchemy as sa
import sqlalchemy.orm as sa_orm
from sqlalchemy.dialects import mysql

from olheidor.persistence.configuration import base

_TIMESTAMP = mysql.DATETIME(fsp=6)
_BIGINT = sa.BigInteger


class BriefingErrorEntity(base.Base):
    __tablename__ = "briefing_error"

    id: sa_orm.Mapped[int] = sa_orm.mapped_column(_BIGINT, primary_key=True, autoincrement=True)
    watch_id: sa_orm.Mapped[int] = sa_orm.mapped_column(
        _BIGINT,
        sa.ForeignKey("watch.id", name="fk_briefing_error_watch", ondelete="CASCADE"),
        nullable=False,
    )
    request_id: sa_orm.Mapped[str] = sa_orm.mapped_column(sa.String(128), nullable=False)
    error_message: sa_orm.Mapped[str] = sa_orm.mapped_column(sa.Text, nullable=False)
    created_at: sa_orm.Mapped[datetime.datetime] = sa_orm.mapped_column(_TIMESTAMP, nullable=False)

    __table_args__ = (sa.Index("ix_briefing_error_watch_id", "watch_id"),)
