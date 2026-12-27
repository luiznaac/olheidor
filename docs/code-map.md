# Code map

Repo navigation: each lane owns its exhaustive module map under its own `docs/code-map.md`; this page indexes the lanes, the seam between them and the repo-root entry points. Keep it an index — never restate a lane's map.

Vocabulary: **module**, **interface**, **seam**, **adapter**.

## Lanes

| Lane | Module map |
| --- | --- |
| `backend` | `backend/docs/code-map.md` |
| `frontend` | `frontend/docs/code-map.md` |

## Cross-lane seam

TODO: name the interface the lanes share and the one change that must cross more than one lane; delete this line when there is none.

## Entry points

Each lane's app entry points live in its module map; the repo-root entry points (the local stack, the composed image and the deploy files) belong here.
