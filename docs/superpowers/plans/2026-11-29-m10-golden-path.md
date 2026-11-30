# M10 · Golden path (branch per task, `m10-*`)

**Goal:** prove that a data engineer can add a source and a datamart end to end by following [docs/ADDING_A_SOURCE.md](../../ADDING_A_SOURCE.md), with every step enforced by the repo. Restructure the repo into shared sources, conformed dimensions and datamarts. Build the missing pieces, then add one real source as a second datamart by following the guide literally, and fix the guide wherever it was wrong.

**Status:** decisions signed off by Vitor on 2026-11-29 (section A). Each task's detailed file list is agreed with Vitor before that task starts.

**Starts after:** PR #4 (hardening, tag releases, notebook task, GOVERNANCE.md) is merged and `v0.1.0` is released and verified. The public flip and the repository rename come after M10.

**Global constraints:** unchanged from the v1 plan and [AGENTS.md](../../../AGENTS.md): Conventional Commits, Vitor the only author, no secrets in code or Terraform, agents never apply Terraform, a few meaningful tests per behavior, and the daily compute quota (each staging run is about 6 minutes).

## A. Decisions (signed off 2026-11-29)

| # | Decision | Why | Rejected |
|---|---|---|---|
| A0 | **Restructure first (Task 10.0):** `sources/<system>/` (ingest, bronze, silver per source system, shared), `conformed/` (shared dimensions such as `dim_date`, `dim_store`, `dim_item`), `datamarts/<mart>/` (that mart's facts, views, notebooks, tests). Stockout Radar becomes `datamarts/stockout_risk/`. | Kimball's bus architecture: marts share conformed dimensions instead of each building its own. Validated by real use when the second mart is added | Restructuring after M10 (moves code twice); no restructure |
| A1 | **FRED** weekly US regular gasoline price (`GASREGW`) as the second source, feeding a new datamart `datamarts/logistics_cost/` | Free API key, so secrets get exercised; tiny, incremental, revisable | EIA (bigger API); Nager.Date (no key) |
| A2 | **Delta-native schema changes, no migrations framework:** the `CREATE TABLE IF NOT EXISTS` in code is the declared schema; additive changes use Delta schema evolution on write; breaking changes rebuild gold (derived) or follow the RUNBOOK for silver; `DESCRIBE HISTORY` is the audit; one **schema drift check** in `dq_checks` compares declared columns with `information_schema.columns` | No new folder, ledger table or task; Delta already records every change per table | Numbered migrations with a ledger (more moving parts) |
| A3 | **CODEOWNERS, review not required** while Vitor is the only person; the team setting is documented | GitHub doesn't let authors approve their own PRs | A second GitHub account |
| A4 | **Consumer contract check in `dq_checks`:** the columns and types of the views the app reads, asserted in every environment. It shares one mechanism with the A2 drift check | Catches a broken consumer in staging with no new grants | Also running the app against staging (another identity path) |
| A5 | **Secret scopes `supply_chain_<env>`**, one per domain and environment, READ for that environment's service principal | Matches the `<env>_supply_chain` catalogs and the datamart structure | Per project; per source |
| A6 | CI's false drift on the staging landing grant stays, documented in GOVERNANCE.md | Least privilege for the staging service principal | `MANAGE` for the staging service principal |
| A7 | The repository name is decided after M10 (`supply-chain-lakehouse` is the candidate) | Decide with two datamarts in place | Renaming now |

## B. Tasks

### Task 10.0: Datamart structure
Move code into `sources/`, `conformed/` and `datamarts/stockout_risk/` without changing behavior. Python stays one package (`src/stockout_radar` modules map to sources and marts; the exact mapping, and whether the package is renamed, is agreed before the task). Gold SQL and notebooks move under their mart; the job YAML can split per mart (`resources/<mart>.job.yml`) or stay one job with mart task groups (decided in the task). Schema naming per mart (for example `stockout_risk_gold`, `logistics_cost_gold`) changes NAMING.md and the project stack, so it's a decision row and a Terraform apply by Vitor. Update AGENTS.md (layout, module map), NAMING.md, DESIGN.md, GOVERNANCE.md, the guide.
**Acceptance:** same 20+1 tasks, same tables and row counts in dev, staging (after merge) and prod (after a tag); `make check` and `make test-spark` green; the app unchanged.

**Done (code and docs, branch `m10-restructure`):**
- Packages ([DECISIONS #61](../../DECISIONS.md)): `lakehouse/` (platform), `sources/m5`, `sources/open_meteo`, `datamarts/stockout_risk`, one wheel. Conformed dimensions are SQL in `conformed/`. The package is not renamed.
- Jobs ([DECISIONS #62](../../DECISIONS.md)): one job per source and mart plus the orchestrator `stockout_radar_pipeline`, which passes its run id down. Cost measured in dev: 610 s against about 374 s for the single job.
- Schemas ([DECISIONS #60](../../DECISIONS.md)): `landing`, `bronze`, `silver`, `conformed`, `stockout_risk`, `ops`. Row counts and the risk view match the legacy schemas in dev (see the README).
- The service principals keep their names: Free Edition cannot rename them.
- The legacy `stockout_radar_<layer>` schemas are dropped in the Task 10.2 infra PR, after staging and prod have rebuilt in the new schemas.

### Task 10.1: CODEOWNERS
**Files:** `.github/CODEOWNERS` (platform-owned: `infra/`, `.github/`, `databricks.yml`, `resources/`; domain-owned: `sources/`, `conformed/`, `datamarts/<mart>/`). GOVERNANCE.md review section, AGENTS.md.
**Acceptance:** a PR touching `infra/` requests the platform owner; the team branch-protection setting is in the public-flip checklist.

### Task 10.2: Secret scopes `supply_chain_<env>`
**Files:** `infra/databricks/project` or `platform` (agreed in the task: scopes are domain-level, so likely `platform`): `databricks_secret_scope` + `databricks_secret_acl` per environment, READ for that environment's service principal, plus engineers in dev; no secret values in Terraform. A script writes `FRED_API_KEY` from `.env` into each scope (extend `scripts/sp_secrets.py` or add a sibling, agreed in the task). `.env.example`, README variable table, NAMING.md, DECISIONS.md.
**Tests:** the script's unit tests mock the Databricks API; `tf-plan` shows only scopes and ACLs.
**Vitor:** Terraform apply; run the script.
**Acceptance:** each scope's ACL lists only its environment's service principal (and admins).

### Task 10.3: Schema drift and consumer contract check
**Files:** `dq_checks` gains one rule family: for each table and view the job declares, the actual columns and types (`information_schema.columns`) equal the declared ones; for the views the app reads, the expected columns also live next to the app's queries (single source shared with the app's tests). RUNBOOK: "Change a table's columns" (additive via schema evolution; breaking: rebuild gold, silver procedure) replaces "Drop a gold table after a column change". GOVERNANCE.md, the guide.
**Tests (local Spark):** an added, removed or retyped column fails the check with a message naming the table and column; a matching schema passes.
**Acceptance:** a staging run fails when the environment's schema differs from the code, or when a PR breaks a view the app reads.

### Task 10.4: The walkthrough: the Kaggle download moves into Databricks, done by Vitor in the workspace UI
Changed on 2026-11-30 ([DECISIONS #69](../../DECISIONS.md)): a FRED key needs an application, so the walkthrough onboards the Kaggle key the repo already uses. Vitor follows `docs/ADDING_A_SOURCE.md` himself, in the workspace UI; agents only answer questions and watch runs read-only.
1. **Key:** put `kaggle_api_token` into `supply_chain_dev` from a scratch notebook (step 2 of the guide); as admin, the same for staging and prod before the pipeline PR merges.
2. **Explore (step 0):** in a dev notebook, download the M5 competition files with the token from the scope into the landing volume.
3. **Pipeline PR:** an `ingest_m5` task in `sources/m5/` that downloads the competition files into `landing.m5` and writes the subset files the bronze streams already read (what `scripts/prepare_m5.py` does on a laptop today), with tests; then `make data`, `make upload` and `KAGGLE_API_TOKEN` leave the laptop path (`.env.example`, README).
4. **Schema change PR:** one additive column on an existing table through Delta schema evolution, released to prod; the drift check proves every environment matches.
5. **Release:** a tag per PR; prod run `SUCCESS`.

The FRED source and the `logistics_cost` datamart (the original 10.4) wait until the FRED key arrives.

Keep a **walkthrough log** in each PR description: every place the guide was unclear, wrong or missing a step, and the fix.

### Task 10.5: Finish the guide (done 2026-11-30)
**Files:** `docs/ADDING_A_SOURCE.md` (no M10 markers; walkthrough log folded in), README documentation list, GOVERNANCE.md.
**Done:** the guide is rewritten UI-first (Git folder and branch, key, your folder, shared files, dev run, storage applied by the platform admin, PR) after sources and marts became discovered and the orchestrator and project infra derived from the folders (DECISIONS #71 and #72). The 13 walkthrough findings are folded into the steps; the status banner and the M10 markers are gone.
**Acceptance:** a cold reader can follow the guide without asking anything.

## C. Vitor's steps

| When | Step |
|---|---|
| Before the 10.4 pipeline PR | Create a free FRED API key and put it into `supply_chain_dev` from a scratch notebook (ADDING_A_SOURCE.md step 2); as admin, the same for staging and prod (DECISIONS #68) |
| After 10.0, 10.2 and the 10.4 infra PR | Terraform applies for the three environments |
| Each release | Tag the validated commit (unless delegated, see the permissions note in the handoff) |

## M10 acceptance

- The M5 files reach the landing volume from a Databricks task that reads the Kaggle key from `supply_chain_<env>`, in dev, staging and prod, released by tags, every prod run `SUCCESS`; a second datamart (FRED, `logistics_cost`) follows when its key arrives.
- The API key exists only in the `supply_chain_<env>` scopes: nowhere in git, `.env`, Terraform state, job parameters or logs.
- One additive schema change reached all three environments through schema evolution, and the drift check shows each environment matches the code.
- A deliberately broken consumer view fails the check (shown once in dev).
- `docs/ADDING_A_SOURCE.md` has no M10 markers and matches what was done.

## Cost and order

Order: 10.0 → 10.1 → 10.2 → 10.3 → 10.4 → 10.5. Each merged PR costs one staging run (about 6 minutes of quota) and each release one prod run. 10.0 and 10.4 are the big ones.
