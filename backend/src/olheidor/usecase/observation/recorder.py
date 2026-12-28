"""Record one adapter snapshot into the observation store."""

from __future__ import annotations

import dataclasses

from olheidor.usecase.commons import exceptions
from olheidor.usecase.commons import time as clock_port
from olheidor.usecase.configuration import transaction
from olheidor.usecase.observation import adapter as source_adapter
from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.observation import store as observation_store
from olheidor.usecase.watch import model as watch_model


@dataclasses.dataclass(frozen=True, slots=True)
class RecordedSnapshot:
    unique_entity_ids: int
    declared_total: int | None


class RecordSourceSnapshot:
    def __init__(
        self,
        store: observation_store.IObservationStore,
        transaction_template: transaction.ITransactionTemplate,
        clock: clock_port.IClock,
    ) -> None:
        self._store = store
        self._transaction = transaction_template
        self._clock = clock

    async def execute(
        self,
        scan_id: int,
        adapter: source_adapter.ISourceAdapter,
        criteria: watch_model.Criteria = (),
    ) -> RecordedSnapshot:
        """Read one source and write its snapshot into the observation store.

        Args:
            scan_id: The scan the observations belong to.
            adapter: The platform adapter that reads the source.
            criteria: The watch's criteria the adapter may use to filter its read.

        Returns:
            The number of unique entity ids read and the source's declared total.

        Raises:
            InvalidArgumentError: If the adapter supplies a value for an attribute it did not declare.
        """
        snapshot = await adapter.read(criteria)
        declared_codes = {attribute.code for attribute in adapter.attributes}
        for entity in snapshot.entities:
            undeclared = [value.attribute_code for value in entity.values if value.attribute_code not in declared_codes]
            if undeclared:
                msg = f"source {adapter.descriptor.slug} supplied undeclared attributes: {', '.join(undeclared)}"
                raise exceptions.InvalidArgumentError(msg)

        entities: list[observation_model.EntityObservation] = []
        seen_entity_ids: set[str] = set()
        for entity in snapshot.entities:
            if entity.source_entity_id in seen_entity_ids:
                continue
            seen_entity_ids.add(entity.source_entity_id)
            entities.append(entity)

        observed_at = self._clock.now()

        async def _write() -> None:
            source_id = await self._store.ensure_source(adapter.descriptor, observed_at)
            attribute_ids = await self._store.ensure_attributes(adapter.attributes)
            await self._store.replace_coverage(
                source_id,
                [attribute_ids[attribute.code] for attribute in adapter.attributes],
            )
            for entity in entities:
                await self._store.record_observation(
                    observation_model.ObservationRecord(
                        scan_id=scan_id,
                        source_id=source_id,
                        entity=entity,
                        attribute_ids=attribute_ids,
                        observed_at=observed_at,
                    )
                )

        await self._transaction.execute(_write)
        return RecordedSnapshot(unique_entity_ids=len(entities), declared_total=snapshot.declared_total)
