# An entity is keyed by its source's own id, and the smallest priced thing is the entity

An entity's id is the key its source publishes: the platform's product or variant id when the payload carries one, otherwise the portal's listing id, otherwise the normalized URL path — never the title, never a cross-source key. A variant is the smallest thing a source prices: a product whose variants carry their own prices is a set of entities, one per variant, so each pack size keeps its own baseline. A pack sold twice — as a variant and as its own product — stays two entities, and there is no cross-source dedupe: two sources listing the same flat are two entities, and a development's `A partir de` price card is dropped at the adapter rather than modelled.

## Considered options

- **Title as the key** — rejected: titles drift and repeat.
- **Cross-source dedupe by street and number, or coordinates** — rejected: portals hide the street as often as they print it, and the same listing's reference number renders at two prices on partner broker domains.
- **The product as the entity** — rejected: one Nuvemshop record carries 250 g at R$ 68,90 and 1 kg at R$ 189,90; a baseline per product would compare pack sizes.

## Consequences

Category is not part of identity; a shop read is scoped to its own coffee collection rather than its whole catalogue.
