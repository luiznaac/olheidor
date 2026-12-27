# One cadence for every watch, and a tick is only a wake-up

Every watch scans once a day at 06:00. One cadence means one sweep bucket: the scheduler holds a single shared sweep task and nothing is registered per watch, so pausing or retiring a watch cancels nothing. chameidor's tick is a wake-up carrying no input, delivered at most once, with no retry and no way to cancel or reschedule a registered task over its API — so `subscription.next_scan_at` is the only clock. A stale `RUNNING` scan is closed `FAILURE` before the next spawn, so there is no boot reconciliation and no `ABANDONED` status; the next scan is set from the finish. Pause freezes a watch, retire hides a source, and resume scans at once. Quiet hours fall out of the cadence: a 06:00 scan has nothing to suppress.

## Considered options

- **A cadence per watch** — rejected: each distinct value is a permanent registration that cannot be cancelled over chameidor's API.
- **A boot reconcile against the clock** — rejected: `next_scan_at` plus the stale-scan closure covers a missed tick with less state.

## Consequences

A missed tick costs one day of one watch, visible only in the scan history, and the shared sweep task must exist before any watch can scan.
