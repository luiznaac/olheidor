# Apartments are new-listing alerts, not price tracking

The apartment concern tracks new listings that meet a set of constraints — neighbourhood, price and private area in square metres — and nothing else: `new` is its only trigger, there is no `drop`, no baseline and no price history, and no `gone` state; a scan's coverage and the health footer's remainder carry what a sweep could not reach. UNA sweeps filtered and closes on its declared total — `precoMin`, `precoMax`, `areaMin`, `areaMax` and `quartos` in the query string, AND-combined — while Chaves na Mão has no price or area filter on the result URL and narrows only by room count, so its scan sweeps the path facet and filters price and area locally. Area means private area where the source publishes it.

## Considered options

- **Drop tracking for apartments** — rejected: no portal publishes a declared list price on a used listing, and the watcher has no history to infer one from.
- **A building shortlist** — rejected: the operator wants the new listings themselves.
- **Recording `gone` for apartments** — struck: the concern is new listings, so absence is left to scan coverage and the health footer.

## Consequences

An apartment watch is configuration only — criteria on neighbourhood, price and area, and the source list — with no baseline to warm up.
