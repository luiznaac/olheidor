# Coverage is proven by the source's declared total

A scan records coverage: `COMPLETE` only when the unique entity ids read equal the total the source declares and the page past the end is empty or 404, `PARTIAL` otherwise. Absence counts only against a `COMPLETE` scan, and the per-source remainder goes in the briefing's health footer. A scan has a 180 s deadline plus hard HTTP timeouts, so a hang is a failure rather than a stall, and robots.txt is waived for this watcher because both apartment portals page only by query string.

## Considered options

- **Assume a source is exhausted when it stops returning** — rejected: a truncated read would let a listing look gone when the watcher simply did not read that far.
- **Trust page one as the source's state** — rejected: the same failure, faster.

## Consequences

A source with no declared total can be read, but its sweep can never close `COMPLETE`, so it cannot prove absence.
