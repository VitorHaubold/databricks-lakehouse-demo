# M10 · Golden path (branch per task, `m10-*`)

**Goal:** prove that a data engineer can add a source end to end by following [docs/ADDING_A_SOURCE.md](../../ADDING_A_SOURCE.md), with every step enforced by the repo. Build the four missing pieces, then add one real source by following the guide literally, and fix the guide wherever it was wrong.

**Status:** draft, written 2026-11-29. Needs Vitor's approval of section A before any task starts.

**Starts after:** PR #4 (hardening, tag releases, notebook task, GOVERNANCE.md) is merged and `v0.1.0` is released and verified. The public flip comes after M10.

**Global constraints:** unchanged from the v1 plan and [AGENTS.md](../../../AGENTS.md): Conventional Commits, Vitor the only author, no secrets in code or Terraform, agents never apply Terraform or deploy staging or prod, a few meaningful tests per behavior, and the daily compute quota (each staging run is about 6 minutes).

## A. Decisions for Vitor (asked as a questionnaire before Task 10.1)

| # | Question | Recommended | Alternatives and their limits |
|---|---|---|---|
| A1 | Which source proves the path? | **FRED** (St. Louis Fed) weekly US regular gasoline price, series `GASREGW`: free API key (exercises secrets), JSON, about 52 rows a year, incremental by date, values can be revised | EIA fuel API: also keyed, a bigger API surface. Nager.Date holidays: no key, so secrets go untested |
| A2 | How do schema changes get versioned? | **Numbered migrations** `sql/migrations/NNN_<what>.sql`, applied by a `migrate` task at the start of the job and recorded in `ops.schema_migrations` (version, checksum, applied time, run ID). An edited applied migration fails the run | Guarded `ALTER` statements inside each `CREATE` file: no ledger, so it's hard to tell what ran where |
| A3 | Who reviews? (GitHub doesn't let authors approve their own PRs) | **CODEOWNERS for structure, review not required** while you are the only person; document the team setting | A second GitHub account as reviewer: real review, but a fake second person |
| A4 | How is staging checked from the consumer's side? | **A contract check in `dq_checks`**: the app's view columns and types are asserted in every environment. No new grants | Also grant the app SP read on staging gold and ops, and run the app with `STOCKOUT_RADAR_ENV=staging`: a real app check, but one more identity path to govern |
| A5 | Secret scope names | **`stockout_radar_<env>`** (scopes are workspace-wide, so the environment is in the name), a NAMING.md row | One scope per source: more scopes, finer access |

## B. Tasks

### Task 10.1: CODEOWNERS and the review rule
**Files:** create `.github/CODEOWNERS` (owners per area: `infra/`, `.github/`, `databricks.yml` and `resources/` platform-owned; `src/`, `sql/`, `notebooks/` domain-owned). Modify `docs/GOVERNANCE.md` (review section), `AGENTS.md` (layout).
**Acceptance:** a PR touching `infra/` requests the platform owner. The public-flip checklist names the branch protection setting a team would turn on.

### Task 10.2: Per-environment secret scopes
**Files:** modify `infra/databricks/project` (a `databricks_secret_scope` per environment and a `databricks_secret_acl`: READ for that environment's service principal, plus engineers in dev). No secret values in Terraform. Extend `scripts/sp_secrets.py` (or add `scripts/source_secrets.py`, Vitor's choice) to write `FRED_API_KEY` from `.env` into each scope. Modify `.env.example`, the README variable table, `docs/NAMING.md` (A5), `docs/DECISIONS.md`.
**Tests:** the script's unit tests mock the Databricks API. `tf-plan` in CI shows the scope and ACL only.
**Vitor:** apply `make tf-project ENV=<env>` for the three environments, run the secrets script.
**Acceptance:** `databricks secrets list-acls stockout_radar_prod` shows only the prod service principal (and admins).

### Task 10.3: Schema migrations
**Files:** `sql/migrations/` (README of the rules: numbered, never edited once merged, idempotent where possible); a `migrate` task function in `tasks` and its entry in `TASKS`; the job task `migrate` first, with the bronze tasks depending on it; `ops.schema_migrations` created by `quality.ensure_ops_tables` or a small new function (decided in the task); tags; `docs/RUNBOOK.md` (replace "Drop a gold table after a column change" with "Change a table's columns"); `docs/ADDING_A_SOURCE.md`.
**Tests (local Spark):** a fresh environment applies every migration once; a re-run applies none; an edited applied migration fails with a clear message; a new migration applies only itself.
**Acceptance:** dev run green with `migrate`; the staging run records the same versions as dev.

### Task 10.4: Consumer contract check
**Files:** `dq_checks` gains a contract rule: the columns and types of `vw_stockout_risk_latest` (and the other objects the app reads) equal a list kept next to the app's queries. One source of truth, shared by the app's tests and the job check (the file location is decided in the task). Docs: GOVERNANCE, ADDING_A_SOURCE.
**Tests:** a local Spark test that removes a column fails the check.
**Acceptance:** a staging run fails if a PR breaks a view the app reads.

### Task 10.5: The walkthrough: add FRED by following the guide literally
Done as a data engineer would, in separate PRs, each through CI, staging and a tag:
1. **Infra PR:** landing volume `stockout_radar_landing.fred`, the scope from 10.2 (if not already there). Vitor applies.
2. **Pipeline PR:** `ingest` FRED client (windows, retries, watermark; `ingest` purpose widened to "HTTP source clients", module map updated); task `ingest_fred` (key from the scope); bronze source `fred_observations`; silver `fuel_price_weekly` with quality rules (date not null, price positive, one row per week); gold `fact_fuel_price_weekly` (week, price, joins to `dim_date`); comments, tags, job tasks, tests. The risk model is not changed.
3. **Migration PR:** evolve the new silver or gold table once through `sql/migrations/`, for example adding `series_id`, released through staging and prod. This proves the schema path across environments.
4. **Release:** a tag per PR; prod run SUCCESS; the app's quality page shows the new rules.

Keep a **walkthrough log** in the PR descriptions: each place where the guide was unclear, wrong or missing a step, and the fix.

### Task 10.6: Finish the guide
**Files:** `docs/ADDING_A_SOURCE.md` (remove the M10 markers, fold in the walkthrough log), `README.md` (documentation list), `docs/GOVERNANCE.md`.
**Acceptance:** a cold reader can follow the guide without asking anything.

## C. Vitor's steps

| When | Step |
|---|---|
| Before 10.2 | Create a FRED API key (free account), put it in `.env` as `FRED_API_KEY` |
| After 10.2 merges | `make tf-project ENV=dev`, `ENV=staging`, `ENV=prod`; run the secrets script |
| After each infra PR in 10.5 | The same applies |
| Each release | Tag the validated commit; start the prod run in the app |

## M10 acceptance

- FRED data flows landing → bronze → silver → gold in dev, staging and prod, released by tags, every prod run `SUCCESS`.
- The API key exists only in the three secret scopes and `.env`, nowhere in git, Terraform state, job parameters or logs.
- One schema change went through a migration in all three environments, recorded in each `ops.schema_migrations`.
- A PR that breaks a consumer view fails in staging (shown once, deliberately, on a throwaway branch run in dev).
- `docs/ADDING_A_SOURCE.md` has no M10 markers and matches what was done.

## Cost and order

Order: 10.1 → 10.2 → 10.3 → 10.4 → 10.5 → 10.6. Each merged PR costs one staging run (about 6 minutes of quota) and each release one prod run. 10.5 is three PRs.
