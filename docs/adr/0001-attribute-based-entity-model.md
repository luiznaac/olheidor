# The entity model is attribute-based

An entity is identity plus declared attributes. `entity` holds the source, the source's own id, url, title and first and last seen. `attribute` declares a fact once with its type, unit and label. `entity_value` holds the current typed value per entity and attribute; `observation` and `observation_value` hold each read. Price is an attribute like any other, and a trigger names the attribute it reads, so a `drop` on price needs no price column.

## Considered options

- **A table per concern** — retail and apartments each get their own tables. Faster at first and costs a migration, a form and a query per concern after; rejected because the model stays generic and the specific part is configuration.
- **An attribute child table beside a per-concern table** — the same cost one level down.
- **One `value` column cast at query time** — not sargable, and a bad value is found by the filter rather than refused by the write: MySQL raises 1292 in strict mode and truncates silently otherwise.
- **A stored generated numeric column guarded by a regex** — a malformed number becomes NULL instead of an error, so a price row has no price and a `below` trigger never fires on it.

## Consequences

- Adding a concern is rows: attributes, coverage, watch, criteria and triggers — no migration.
- A source that cannot supply an attribute is named in the health footer, never quiet.
- The hot query gains one indirection: a trigger names its attribute instead of a column existing.

## What would reverse it

A concern whose facts are relations between things rather than a flat set of facts about one thing.
