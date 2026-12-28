"""SQLAlchemy adapter for the briefing error outbound port."""

from __future__ import annotations

import datetime

from olheidor.persistence.briefing import entity as orm
from olheidor.persistence.configuration import timestamps, transaction


class SqlAlchemyBriefingErrorRepository:
    async def record_error(
        self,
        *,
        watch_id: int,
        request_id: str,
        error_message: str,
        created_at: datetime.datetime,
    ) -> None:
        """Insert one failed briefing POST's error row.

        Args:
            watch_id: The watch whose briefing failed to post.
            request_id: The derived X-Request-ID the POST carried.
            error_message: The failure detail.
            created_at: The time the failure was recorded.
        """
        session = transaction.current_session()
        session.add(
            orm.BriefingErrorEntity(
                watch_id=watch_id,
                request_id=request_id,
                error_message=error_message,
                created_at=timestamps.to_db(created_at),
            )
        )
        await session.flush()
