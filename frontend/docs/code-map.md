# Code map

Module → key files → seam index, plus the app entry points; seeded from the scaffold — re-author it with the `code-map` skill as the project's modules grow.

## Modules

### `src/api/` — the wire layer
**Purpose**: the typed client, the TanStack Query hooks and the hand-maintained DTO mirror. Every backend call crosses here; a component never calls `fetch`.
**Files**: `src/api/client.ts`; `src/api/queries.ts`; `src/api/types.ts`
**Seam(s)**:
- **Wire contract** — `src/api/types.ts` is the hand-maintained mirror of the backend edge DTOs; a backend DTO change updates it in the same commit. It is synced by hand, not generated, so a shape mismatch is a bug in the mirror.
- **Data seam** — `src/api/client.ts` holds the `request` wrapper, `ApiError` and the `api` object (`api.getHealth()`, watches CRUD/pause/resume, revisions, sources, attributes, subscriptions retire/resume, scans), with `BASE` from `VITE_API_BASE` (default `/api`); `src/api/queries.ts` holds the `useQuery` hooks (`useHealth`, `useWatches`, `useWatch`, `useWatchRevisions`, `useSources`, `useAttributes`, `useSubscriptions`, `useScans`) and their invalidation-owning mutations. A new call is a typed function in `client.ts`, a hook in `queries.ts`, then consumption from a page — in that order.

### `src/pages/` — route-level screens
**Purpose**: one component per route, composing the shared chrome and a query hook.
**Files**: `src/pages/Dashboard.tsx`; `src/pages/Watches.tsx`; `src/pages/WatchEditor.tsx`; `src/pages/Subscriptions.tsx`; `src/pages/Scans.tsx`
**Seam(s)**: `Dashboard.tsx` is the operations console — health, latest sweep totals, subscription totals, watch cards with per-source status for the watch's current sources and a recent-scans table, wired through `useHealth`/`useWatches`/`useSubscriptions`/`useScans` with loading/error `Panel` states; `Watches.tsx` lists watches and pauses/resumes them, `WatchEditor.tsx` is the workbench (`NewWatchPage`/`EditWatchPage`: builder, live definition, draft payload and an expandable revision rail), `Subscriptions.tsx` shows state/`next_scan_at` and retire/resume, `Scans.tsx` is the sweep board grouped by sweep day into tiles with status, coverage, hits, duration and error; a new screen is a page component added to the route table in `src/App.tsx`.

### `src/components/` — shared chrome
**Purpose**: presentational components that take props/children and fetch nothing.
**Files**: `src/components/Layout.tsx`; `src/components/Panel.tsx`; `src/components/DateField.tsx`; `src/components/WatchDefinition.tsx`; `src/components/scanTone.ts`; `src/components/icons.tsx`
**Seam(s)**: `Layout` is the shell (`<header>` plus `<Outlet />`) every nested route renders inside; `Panel` is the reference titled container. Adding data fetching or state here is the wrong seam — it belongs in a page or a hook. `DateField` is the locale-independent date control (shows `dd/MM/yyyy`, value stays ISO); it is the only module allowed to wrap a native `<input type="date">` (its hidden picker), enforced by the lib guard test. `WatchDefinition` renders a revision's criteria and triggers for the list and revision history. `scanTone.ts` holds the shared `ScanTone` class maps (text, badge, bar) both console pages consume.

### `src/lib/` — pure helpers
**Purpose**: framework-free logic — formatting, dates, calculations — the only Vitest-covered surface.
**Files**: `src/lib/format.ts`; `src/lib/dates.ts`; `src/lib/watchForm.ts`; `src/lib/ops.ts`; `src/lib/nativeDateInput.ts`; their `*.test.ts` siblings; `src/lib/nativeDateInputGuard.test.ts`
**Seam(s)**: no React imports; a helper is a plain exported function and its sibling `*.test.ts` pins it. `dates.ts` parses day-first/ISO input into the canonical ISO day and reports whether a value is ISO; `format.ts` renders an ISO day back to `dd/MM/yyyy`, the local day and time of an instant (`formatDay`/`formatTime`), timestamps to local day-first `dd/MM/yyyy HH:mm` and scan durations to seconds; `watchForm.ts` hydrates a watch into editable rows, validates them against the attribute catalog and builds the wire payload; `ops.ts` derives the console summaries (latest scan per source, `latestScansForWatch`/`watchSourceStatuses` over current subscriptions, latest sweep scans by the board's day key, scan totals and tone, subscription totals, watch summary, next sweep clock, scans grouped by day); `nativeDateInput.ts` is the pure scanner the guard test runs over `components/` and `pages/`. `vitest.config.ts` restricts `include` to `src/lib/**/*.test.ts`, so a page or component needs the `include` glob (and a jsdom/render-test setup) widened before its test would run.

### Repo root — build, theme, proxy, CI
**Purpose**: the Vite/Biome/TypeScript toolchain, the theme tokens and the dev-server wiring.
**Files**: `vite.config.ts`, `vitest.config.ts`, `biome.json`, `tsconfig.json`, `tsconfig.app.json`, `tsconfig.node.json`; `Dockerfile`; `src/index.css`; `index.html`; `package.json`; `.env.example`; `.github/workflows/ci.yml`
**Seam(s)**: `vite.config.ts` owns the production `base` path and, via `loadEnv`, the dev server's port (`FRONTEND_DEV_PORT`, default `5273`, strict) and `/api` proxy (`VITE_API_TARGET`, default `http://localhost:8080`); `Dockerfile` is the creation-only frontend build-stage fragment (`npm run build` → `/fe/dist`) that a project's root image composes and creation keeps out of the lane; `src/index.css`'s `@theme` block is the token source (no `tailwind.config.js`); `package.json`'s `check` script (typecheck + Biome + Vitest) is the fast gate, mirrored by CI.

## Entry points

- `index.html` — the Vite document; loads `src/main.tsx`.
- `src/main.tsx` — mounts React with the TanStack `QueryClient` and the browser router (`basename` from `BASE_URL`).
- `src/App.tsx` — the route table: `Layout` as the shell with `Dashboard` as the index route plus `/watches`, `/watches/new`, `/watches/:watchId`, `/subscriptions` and `/scans`.
- `vite.config.ts` — the dev server (port `FRONTEND_DEV_PORT`, default `5273`, strict) and the `/api` proxy; the production build's base path.
