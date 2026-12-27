# An observation more than 60% away from its entity's last observation is suspect

An observation more than 60% away from the entity's last observation is stored as `suspect`, reported, and never becomes the baseline; the next observation is compared against the last non-suspect one. The threshold is deterministic, not a model's judgement: a rule has to be reproducible from stored inputs, and a model call in the scan path hides failures the operator cannot argue with.

## Considered options

- **A model deciding whether a price looks real** — deferred: an un-reproducible step in the ingest path; revisit if the threshold visibly misfires.
- **Dropping the reading** — rejected: the fact that the source published it is information.

## Consequences

A genuine repricing takes a second observation before the baseline moves.
