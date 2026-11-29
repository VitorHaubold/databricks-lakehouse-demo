# frontend

## Purpose
The local Next.js app (App Router, TypeScript) that shows pipeline status, pipeline quality and stockout risk. It reads Databricks on the server only, as the `sp_stockout_radar_app` service principal (OAuth M2M), and starts the pipeline job on request. Design: `docs/DESIGN.md` section 10.

## Must not
- Expose a secret or token to the browser: no `NEXT_PUBLIC_` variables, and every file in `src/lib/server/` starts with `import "server-only"`.
- Import `src/lib/server/` from a client component. Pages and route handlers (server code) call it; client components call the API routes.
- Take the catalog from a request. It comes from `getConfig()` (`<STOCKOUT_RADAR_ENV>_supply_chain`).
- Put a value into SQL text. Every value is a bound named parameter; the SQL text is constant except the config-derived catalog identifier.
- Read `process.env` outside `src/lib/server/env.ts`, or call `getConfig()` at module load (the build must not need real values).
- Add a package without a line in `docs/DECISIONS.md`.

## Routes and views
| Route | What |
|---|---|
| `/`, `/quality`, `/risk` | Server components that call `lib/server` directly (`dynamic = "force-dynamic"`, no data at build time). `/risk` filters come from the query string (`store`, `item`, `level`). |
| `GET /api/health` | `{ ok: true }`; touches neither Databricks nor settings |
| `GET /api/status`, `/api/quality`, `/api/risk` | JSON; `/api/risk` returns 400 on a `ValidationError` |
| `POST /api/pipeline/run` | Starts the job (POST only; Next answers other methods with 405) |
| `GET /api/pipeline/runs/<runId>` | Run and task states; 400 unless `runId` is digits |

Empty-state rule: a missing table, view or schema (`isTableNotFound` in `lib/server/problems.ts`) shows "No data yet", never an error. Prod has no data until its job has run. Any other failure shows `describeError` text: setting names, HTTP codes or "Workspace unreachable", never tokens, secrets or raw errors.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Server code lives in `src/lib/server/`, one small file per concern (env, auth, rest, sql, queries, cache). | Keeps the secret-handling code in one place that `server-only` protects. |
| 2026-11-28 | Tests are colocated (`*.test.ts`), mock only `fetch` and `@databricks/sql`, and alias `server-only` to an empty module in `vitest.config.ts`. | Both are external; `server-only` throws outside a React server environment. |
| 2026-11-28 | `getStatus` never throws on network failure; a missing job gives `jobDeployed: false`. | The status view must explain a broken connection, and prod has no job until the first prod deploy. |
| 2026-11-28 | `next.config.ts` lists `@databricks/sql` in `serverExternalPackages`. | The driver's native lz4 addon cannot be bundled; Node loads it from `node_modules`. |

## Commands
| Command | What it does |
|---|---|
| `npm install` | Install packages (`make setup` does this) |
| `npm run dev` | Dev server at http://localhost:3000, reads the root `.env` |
| `npm run build` / `npm start` | Production build and server |
| `npm run check` | ESLint, `tsc --noEmit`, Vitest |
