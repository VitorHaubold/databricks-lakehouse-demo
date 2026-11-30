# Simple jobs: a data engineer writes notebooks and SQL, nothing else

**Status:** draft for Vitor's approval, 2026-11-30. Agreed in conversation the same day, after Vitor tried onboarding a source in the workspace UI.

## Why

Vitor built a complete ETL in the Databricks UI: a download, bronze, silver and gold in one PySpark notebook, plus a SQL script for the tables. He then called it "exactly how a data engineer would create an ETL".

The repo's own onboarding path asked for much more:
- `job.yml`;
- `__init__.py`;
- `AGENTS.md` and `CLAUDE.md`;
- a pytest with mocked HTTP;
- a regenerated orchestrator;
- an admin Terraform apply.

His verdict: "Data engineers don't code like AI." The process must be **crystal clear and as simple as possible for humans**, built on Databricks features instead of repo plumbing.

## Goals

1. **Only notebooks and SQL.** An engineer adds or changes an ETL by writing PySpark notebooks and SQL files, plus one small settings file per job. They know exactly where each file goes.
2. **Credentials:** they come only from `dbutils.secrets.get` on the environment's scope, and are never committed.
3. **Promotion:** the same files run in dev, staging and prod. The catalog is the only environment parameter.
4. **One manual step:** after a merge, CI/CD does everything (infrastructure, deploy, the staging run) except the release tag.
5. **Independent jobs:** each job runs on its own schedule, or when tables it reads change. Crossing lineages are handled by Databricks, not by a central ordering file.

## Non-goals

- **Tests and quality checks per job:** parked by Vitor. The safety net for now is the drift check, Delta schema enforcement and the staging gate.
- **Rewriting the existing jobs** (M5, Open-Meteo, `stockout_risk`) in this change. They move over later, one at a time (approach C).
- **A migrations framework.**
- **Lakeflow Declarative Pipelines.**

## Anti-goals (failure even if it works)

- An engineer has to write YAML beyond the small settings file, an `__init__.py`, or agent files.
- A credential appears in git, a notebook's committed output, a job parameter or a log line.
- One source is downloaded by two jobs, or one table is created by two jobs.
- Anyone changes staging or prod by hand, or holds a staging or prod service principal secret.

## Constraints

- **Databricks Free Edition** (`docs/LIMITATIONS_LOG.md`):
  - serverless only;
  - at most 5 concurrent job tasks;
  - a daily compute quota;
  - one workspace.
- **Repo rules in `AGENTS.md`:**
  - agents never apply Terraform or push;
  - the plan guard runs before every apply;
  - no secrets in Terraform;
  - Conventional Commits;
  - Vitor is the only author.
- **Prod keeps working through the whole change:** the old-style jobs keep running until each is converted.

## Approaches considered

| | Approach | Trade-off | Chosen |
|---|---|---|---|
| A | Add the new job style next to the old one, and leave the old jobs as they are | Fast and safe, but two styles stay forever | |
| B | Convert every existing job to the new style now | One style right away, but the biggest and riskiest change | |
| C | A now, starting with fuel prices; then convert one existing job at a time, each proven equal in staging | The end state of B at the risk of A; two styles for a while, documented as temporary | **Yes** (Vitor) |

Decided earlier in the same conversation:
- **How the job definition is made.** Vitor picked a generator notebook the engineer runs in the UI. Rejected:
  - CI committing the file to the branch;
  - Python bundle configuration (unknown whether the UI's Deploy supports it);
  - one generic runner job.
- **How a table's shape is defined and changed.** Vitor picked option 3: the job's own `CREATE` plus Delta schema evolution. Rejected:
  - reconciling from separate DDL files;
  - run-once change scripts.

## Decisions (Vitor's)

1. **A job is a folder, and it may go all the way from landing to gold**, in one notebook or several. Engineers code the way they want, within three rules:
   1. **One owner per table:** exactly one job holds a table's `CREATE`. Other jobs may write to it, but never redefine it.
   2. **One ingestion per source:** a source is downloaded by one job only. Every other job reads that job's silver tables.
   3. **Shared writers don't collide:** several jobs may write one table only if they never run at the same time, or each writes its own slice (a partition or key range). This is stated in a comment next to the table's `CREATE`.
2. **Tables are created by the job's own code.** That's a `CREATE TABLE IF NOT EXISTS` in a notebook cell or a SQL file. There is no separate DDL layer and no DDL step in CI.
   - **Adding a column:** the write turns on schema evolution for that write only (`.option("mergeSchema", "true")`, never the session-wide setting). The same PR adds the column to the `CREATE`.
   - **Dropping or renaming a column, narrowing a type:** not automatic. Gold is rebuilt; silver follows a RUNBOOK step.
3. **Dev is free.** In `dev_supply_chain`, engineers create and alter anything, by hand or in code. Staging and prod get only what the committed job code creates.
4. **Each job runs on its own schedule** (option B):
   - either a time-based schedule,
   - or "run when these tables are updated" (Databricks table update trigger).
5. **CI applies the project Terraform** (schemas, volumes, grants):
   - on every merge, for staging;
   - on every release, for prod.

   The plan guard still blocks deletes and replacements. **Condition:** no person can act as the staging or prod service principal.
6. **The release tag is the only manual step.**
7. **New-style gold tables live in one shared `gold` schema**, next to `landing`, `bronze`, `silver`, `conformed` and `ops`.
   - Table names start with the job or domain (`gold.fuel_prices_monthly`), following NAMING.md's gold patterns.
   - Terraform creates `gold` like the other base schemas. In prod, analysts read all of it.
   - The app reads a gold table only through an explicit table grant, the same deliberate step as `app_marts` today.
   - The existing `stockout_risk` and `conformed` schemas stay until their jobs are converted.
8. **Terraform is planned only on `main`.**
   - Pull request runs get no environment secrets, so the PR jobs that use them today (`tf-plan` and `bundle` validate against staging) leave `ci.yml`.
   - The deploy run after the merge plans, guards and applies, then validates and deploys the bundle.
   - A refused plan turns the staging deploy red until a fix PR lands. No new identities are needed.

## Design

### Where an engineer's files go

```
jobs/
  fuel_prices/                     # one folder per job; the folder name is the job name
    settings.yml                   # the only non-SQL, non-PySpark file (below)
    01_ingest_fuel_prices.ipynb    # steps run in their number order
    02_bronze_fuel_prices.ipynb
    03_silver_fuel_prices_weekly.sql
    04_gold_fuel_prices_monthly.ipynb
```

- **Steps are the notebooks (`.ipynb`) and SQL files (`.sql`) directly in the job folder**, named `NN_<what it does>`. They run in `NN` order, one after another. Each step is one task in the Databricks job, so a failed step is retried alone. A job may also have a single step. Names follow NAMING.md: tasks are `<layer>_<entity>` or a verb. *(My call: steps sit flat in the folder, with no `notebooks/` or `sql/` subfolders, so the run order is visible in one listing.)*
- **Notebooks read two widgets: `catalog` and `env`.** The job passes them; in dev, the defaults are `dev_supply_chain` and `dev`. SQL files get `:catalog` and start with `USE IDENTIFIER(:catalog || '.<schema>')`, as the existing SQL does.
- **A notebook names every table it writes in a variable set from the catalog**, for example `silver = f"{catalog}.silver.fuel_prices_weekly"`, and creates it with `CREATE TABLE IF NOT EXISTS {silver} (...)`. The drift check reads these statements. *(My call: any variable name works, so the existing rule that it must be called `target` goes away.)*
  - **What discovery reads:** a variable assigned a literal `f"{catalog}.<schema>.<table>"` in the same notebook, and a `CREATE TABLE IF NOT EXISTS {<that variable>}` statement in `spark.sql(...)`, both read with regular expressions as today. *(My call.)*
  - **What it doesn't read:** a table made only by `saveAsTable`, `writeTo` or `CREATE TABLE ... AS SELECT`, or a name built in a loop, is not declared. That breaks decision 2: every table has a `CREATE` with its columns. The drift check can't see it, and the review rule says so.
- **Credentials** are read with `dbutils.secrets.get(scope=f"supply_chain_{env}", key="<source>_<name>")`.
  - The key goes into the scope from a scratch notebook outside the Git folder, as today (`docs/ADDING_A_SOURCE.md`).
  - Committed notebooks must not contain outputs: the Git folder default.
- **No `__init__.py`, `AGENTS.md`, `CLAUDE.md` or tests are required in a job folder.**

### `settings.yml`

Two to four lines. This is all of it:

```yaml
description: EIA weekly U.S. retail fuel prices from Kaggle   # required: the comment of the job and of its landing volume
schedule: "0 0 6 * * ?"                                        # Quartz cron in UTC, or ...
# run_after:                                                   # ... the tables whose update starts this job
#   - silver.sales_daily
#   - silver.fuel_prices_weekly
landing_volume: true                                           # optional: create landing.<job> for downloaded files
```

- `schedule` and `run_after` are mutually exclusive. A job with neither runs only when started by hand. Table names leave out the catalog.
- Schedules and triggers are active only in prod. In dev and staging they're paused, as today (the bundle's target settings).

### The job definition is generated, never written

- **The generator** is a notebook, `jobs/_generate`, that the engineer runs in the workspace UI (**Run all**) after adding or renaming a step. The engineer then commits from the Git folder (**Commit & Push**), as for any other file. Generated files go in `resources/jobs/<job>.job.yml` and `resources/validation.job.yml` *(my call)*, and the bundle's `include` lists `resources/*.yml` and `resources/jobs/*.yml`. The output is deterministic (sorted, no timestamps), so the CI stale check compares exact text.
  - It reads every `jobs/*/settings.yml` and step file.
  - It writes the bundle job files into the same Git folder: one generated YAML per job, plus the staging validation job (below). The engineer commits them together with their change.
  - Its code is a plain Python module that CI and a laptop (`make jobs`) run too.
- **Generated tasks:** one per step, in order, each depending on the one before.
  - Notebook steps get `catalog` and `env` as base parameters.
  - SQL steps get `catalog` and the warehouse.
  - Every task gets the existing timeout and retry defaults.
  - The job gets `run_id` and `as_of_date` parameters, as today.
- **A CI test fails when a generated file is stale**, and prints the regenerated content (as `test_orchestrator.py` does today).
- **Mapping `run_after`:** it becomes the job's `trigger.table_update` with `condition: ANY_UPDATED`, the tables qualified with `${var.catalog}`.

### Staging validation run

The staging gate stays: "deploy, run everything once, require `SUCCESS`". With independent jobs, there's no natural single run, so the generator writes a validation job:
- It runs every new-style job once, in an order derived from `run_after` (topological; ties by name), then `dq_checks`.
- The existing orchestrator for old-style jobs runs first, unchanged.
- `deploy.yml` runs this one job and requires `SUCCESS`, as today.

It exists in every environment but is never scheduled.

### Infrastructure from the folders, applied by CI

- **AWS access for CI:** today the GitHub OIDC role `stockout-radar-github-actions` can read the state and write its lock file (`*.tflock`), but it cannot write state.
  - CI applies need `s3:PutObject` on the project states (`databricks/project/staging.tfstate`, `prod.tfstate`), granted only to the `environment:staging` and `environment:prod` subjects.
  - This is an `aws/main` change, applied once by the admin before CI applies anything.
  - Pull request runs no longer assume this role, because of decision 8, so its pull request trust can be removed in the same change.

- **Volumes:** Terraform's project stack derives one `landing.<job>` volume for each `jobs/*/settings.yml` with `landing_volume: true`. Its comment comes from `description`.
- **Schemas:** the existing derivation stays for the old-style folders.
- **The plan guard** derives the allowed volume names from the same files.
- **`deploy.yml`, on merge:** plan and guard the staging project stack, apply it, then deploy the bundle, then run the validation job.
- **`release.yml`, on a tag:** the same for prod, without the run.
- **The service principals' new rights** (by the platform stack, which an admin keeps applying by hand, since it changes rarely): enough to create schemas and volumes and manage grants in their own catalog only. The platform apply and the `aws/main` apply are a one-time admin pre-step before CI applies anything.
- **Secret isolation:**
  - The `staging` and `prod` GitHub environments only release their secrets to deployment runs from `main` (staging) and from `v*` tags (prod).
  - Pull request runs get no environment secrets.
  - In Databricks, no user or group gets the "Service principal: User" role on the staging or prod principals, so nobody can run jobs as them. *(My call: enforced, not just documented. The platform stack manages each principal's access rule set, so a role granted by hand shows up as drift in the next platform plan.)*

### Drift check and ownership

- **Discovery is extended to `jobs/*/`:** the `CREATE` statements in its notebooks and SQL files become declared tables.
- **The duplicate-table check:** two folders declaring the same table fail, naming both. That enforces rule 1 across old and new styles.
- **`dq_checks` covers new-style tables:** it compares each environment's tables with these declarations, as it does for old-style tables.

### Documentation

`docs/ADDING_A_SOURCE.md` becomes "Adding or changing a job". It holds:
- the folder layout above;
- the settings file;
- the generator click;
- the three rules;
- the credential snippet;
- the promotion path (PR → staging → tag);
- a worked example, fuel prices.

The old-style sections move to the end, marked "existing jobs, until converted".

## Folder structure (agreed with Vitor)

End state, after every existing job is converted:

```
jobs/                          the only folder data engineers touch
  _generate                    notebook: Run all after adding or renaming a step
  fuel_prices/                 settings.yml + numbered notebooks and SQL steps
  m5/  open_meteo/  conformed_dimensions/  stockout_risk/   (converted later, same shape)
resources/                     generated job files; never edited by hand (Databricks bundle convention)
lakehouse/                     platform team only: the drift and contract checks and the generator code
infra/                         Terraform (platform admin)
frontend/                      the app
docs/  scripts/  tests/  .github/  databricks.yml
```

- **During the transition**, the old-style folders stay: `sources/`, `conformed/`, `datamarts/`, and the engines in `lakehouse/`.
- **Each conversion PR** moves one of them into `jobs/<name>/`, proves the same row counts in staging, and deletes the old folder.
- **When the last one has moved**, `sources/`, `conformed/` and `datamarts/` are gone, and `lakehouse/` keeps only the checks and the generator. Renaming it to `platform/` then is optional: one PR, decided at that point.

## Rollout (approach C)

1. **Probe in dev** whether Free Edition allows table update triggers, and which `condition` format the CLI accepts.
   - **If they're not allowed:** `run_after` jobs run in prod as tasks chained after their upstream jobs, inside one scheduled pipeline. That's the simpler option A, which Vitor accepted as the fallback ("if it complicates too much, let's do A"). `schedule` jobs keep their own schedules.
   - **Build order:** the fallback is built only if the probe fails.
2. **Platform:** build the platform pieces (generator, discovery, Terraform, plan guard, CI apply, secret isolation), with the existing jobs untouched.
3. **First new-style job:** Vitor builds `jobs/fuel_prices/` in the UI from his notebooks, through dev, then staging, then a tag.
4. **Convert every existing job before v1.0.0**, one PR each: Open-Meteo, M5, conformed, stockout risk. Each is proven equal in staging by row counts and the drift check, then its old folder is deleted.
5. **Delete the old structure, then tag v1.0.0:** `sources/`, `conformed/` and `datamarts/` are gone, and `lakehouse/` keeps only the checks and the generator. Vitor, 2026-11-30: "For us to move from v0 to v1, we need to first simplify like we discussed"

## Left to the builder

- The generated file names and locations, the generator's module name, and its tests.
- Exact retry and timeout defaults per task type.
- How the validation job's topological order handles a cycle: fail with the cycle named.
- How to split the platform work into reviewable PRs.

## Open questions

None. Vitor answered both on 2026-11-30: decisions 7 (a shared `gold` schema) and 8 (plans only on `main`).
