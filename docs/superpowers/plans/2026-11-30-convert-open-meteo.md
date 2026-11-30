# Convert open_meteo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `sources/open_meteo` becomes `jobs/open_meteo/`: notebooks and SQL plus `settings.yml`. It keeps the same tables, columns and landing files, and staging proves it. This is the first conversion on the way to v1.0.0.

**Architecture:**
- **The steps are plain PySpark.** The weather client (retries included), the bronze load (batch with an anti-join on `_source_file`, as in the fuel-prices example) and the silver MERGE are written inline.
- **Shared code:**
  - quality rules and quarantine go through one helper, `lakehouse.quality.check`;
  - run logging goes through `lakehouse.runtime.log_run`.

  Generated jobs install the wheel so the notebooks can import them.
- **The bronze and silver engines stay for now.** m5 still uses them, and they are deleted at v1.0.0.

**Tech Stack:** PySpark, Delta, Databricks Asset Bundles, the generator from the simple-jobs plan.

**Spec:**
- `docs/superpowers/specs/2026-11-30-simple-jobs-design.md`;
- the simple-jobs plan's "Then, to v1.0.0" section.

**Vitor's decisions (2026-11-30):**
- "One shared helper" for the quality check and run logging;
- "Inline, drop tests" for the HTTP client's retries.

## Global Constraints

- **Same objects:**
  - the tables `bronze.open_meteo_daily`, `silver.weather_daily` and `ops.ingest_watermarks` keep the same names, columns, types and comments;
  - the landing files keep the layout `landing/open_meteo/daily/<location_id>/<start>_<end>.json`;
  - the volume `landing.open_meteo` keeps its comment "Open-Meteo API responses as landed JSON".
- **Checks:**
  - the strict drift check (`dq_checks`) passes in staging;
  - `make tf-plan-project ENV=staging|prod` says `No changes`.
- **Notebooks:** widgets `catalog`, `env` and `run_id` (the job passes `run_id`). Never hard-code a catalog.
- **The quality rules stay as they are** (`sources/open_meteo/rules.py`): `keys_not_null`, `temperature_in_range`, `precipitation_in_range`.
- **Repo rules (AGENTS.md):**
  - no push, no Terraform apply, no `--no-verify`, no AI trailers;
  - `make check` before every commit;
  - dev deploys and runs are allowed, and nothing touches staging or prod by hand.

## Review Focus

1. **Bronze re-reads the history.** A run with no new files writes 0 rows and leaves the watermark unchanged. → Task 2, test `test_weather_job_is_idempotent`.
2. **A bad API payload** (arrays of different lengths). It fails the ingest step, and files written before it stay. → Task 2, test `test_bad_payload_fails_and_keeps_earlier_files`.
3. **A row that fails a rule** lands in `ops.quarantine` and never in silver. → Task 1, test `test_check_quarantines_failing_rows`.
4. **Staging run order.** The weather job must run after `source_m5` and before `mart_stockout_risk`, because the mart reads `silver.weather_daily`. → Task 2, orchestrator test `test_new_jobs_run_after_old_sources_and_before_conformed`.
5. **The dev volume.** In dev, Terraform skips job volumes, so the dev plan wants to destroy `landing.open_meteo`. Vitor runs one `terraform state rm` in dev (Task 3), and the data stays.

---

### Task 1: Notebook helpers, and the wheel in generated jobs

**Files:**
- Modify:
  - `lakehouse/quality/__init__.py`, plus a new `lakehouse/quality/check.py`;
  - `lakehouse/runtime/__init__.py` and `lakehouse/runtime/runs.py`;
  - `scripts/generate_jobs.py`;
  - `scripts/tests/test_generate_jobs.py`;
  - `docs/ADDING_A_JOB.md` (a "Quality rules" section);
  - `lakehouse/quality/AGENTS.md` and `lakehouse/runtime/AGENTS.md`.
- Test: `tests/spark/test_notebook_helpers.py`.

**Interfaces:**
- **Produces:**
  - `check(spark, catalog: str, table: str, df: DataFrame, rules: dict[str, str], run_id: str) -> DataFrame`:
    - `table` is `schema.table`, and each rule maps a name to a SQL boolean;
    - it runs `ensure_ops_tables`, `split` and `record`, then returns the valid rows;
    - an empty `rules` raises `ValueError`.
  - `log_run(spark, catalog: str, env: str, run_id: str, task: str, rows_out: int, started_ts: datetime, rows_in: int = 0, status: str = "success") -> None`: shares its code with `record_run`, so both write the same `ops.pipeline_runs` row.
- **Generated jobs:**
  - every rendered job gets `environments: [{environment_key: default, spec: {environment_version: "6", dependencies: [../../dist/*.whl]}}]`, the same as `sources/m5/job.yml`;
  - every notebook task gets `environment_key: default`;
  - SQL tasks are unchanged.

- [ ] **Step 1: Write the failing tests.**
  - `test_check_quarantines_failing_rows`: 3 rows, 1 failing `temp_max_c BETWEEN -40 AND 55`. Expected: 2 rows returned, 1 row in `ops.quarantine` with that rule name, and the `dq_results` rows written.
  - `test_check_without_rules_fails`.
  - `test_log_run_writes_one_pipeline_runs_row`.
  - In `test_generate_jobs.py`, `test_notebook_tasks_install_the_wheel`.
- [ ] **Step 2: Check that they fail, then implement.** Then run `make check` and `JAVA_HOME=$HOME/.local/opt/jdk17 uv run pytest tests/spark/test_notebook_helpers.py -m spark -q`.
- [ ] **Step 3: Prove it in dev.**
  - Write a throwaway `jobs/zz_helper/` whose notebook calls `check` and `log_run`;
  - run `make jobs`, then `make deploy ENV=dev`, then run that one job in dev with `databricks bundle run -t dev zz_helper --var notification_email=...`.
  - Expected: `SUCCESS`.
  - Then delete the folder, run `make jobs` and deploy again, so the job is removed.
- [ ] **Step 4: Commit.** `feat(quality): check and log_run helpers for job notebooks`

### Task 2: `jobs/open_meteo/`, and `sources/open_meteo` deleted

**Files:**
- Create in `jobs/open_meteo/`:
  - `settings.yml`: `description: "Open-Meteo API responses as landed JSON"`, `run_after: [silver.sales_daily]`, `landing_volume: true`;
  - `01_ingest.ipynb`:
    - the watermark table, `CREATE TABLE IF NOT EXISTS {catalog}.ops.ingest_watermarks`, with the same columns and comments as today;
    - `WEATHER_LOCATIONS` from `lakehouse.config`;
    - date windows of at most 366 days, from `HISTORY_START` to the latest `silver.sales_daily` date;
    - the archive URL, and a fetch with 3 attempts and 2 s, then 4 s backoff on connection errors, timeouts, 429 and 5xx;
    - a check that the daily arrays have equal lengths;
    - one file per window, and the watermark moves after each file;
    - `log_run`;
  - `02_bronze.ipynb`:
    - `CREATE TABLE IF NOT EXISTS {catalog}.bronze.open_meteo_daily`, with the columns of `declared_bronze(SOURCES)` in the same order: `latitude`, `longitude`, `timezone`, `daily` (struct), `_rescued_data`, `_ingest_ts`, `_source_file`, `location_id`;
    - a batch JSON read with the explicit schema;
    - an anti-join on `_source_file`, then append;
    - `_rescued_data` is NULL, `location_id` comes from the path regex `/daily/([^/]+)/`;
    - `log_run`;
  - `03_silver.ipynb`:
    - `CREATE TABLE IF NOT EXISTS {catalog}.silver.weather_daily`, the columns and comments from `tables.py`;
    - the `weather_daily` transform from `transform.py`;
    - the latest `_ingest_ts` per (`location_id`, `weather_date`);
    - `check(...)` with the three rules;
    - a MERGE on the keys that updates only changed rows, with `_updated_ts`;
    - `log_run`;
  - `04_docs.sql`: the content of `98_comments.sql` plus `99_tags.sql`.
- Delete:
  - `sources/open_meteo/`;
  - its line in `.github/CODEOWNERS`;
  - the open_meteo-only Spark tests, which become notebook tests.
- Modify:
  - `scripts/orchestrator.py`: new-style jobs run after the old sources and before `conformed_dimensions`;
  - `scripts/generate_jobs.py`: a `run_after` on a table owned by `conformed` or `datamarts.*` raises "convert <owner> first";
  - `tests/spark/conftest.py`, `tests/spark/test_pipeline.py`, `test_bronze.py`, `test_silver.py`, `test_ingest_task.py`, `test_schema_drift.py`: the weather steps run through `tests/notebooks.py` `run_notebook`, and `requests.get` is monkeypatched because it's HTTP;
  - `lakehouse/tasks` tests that name `ingest_weather`;
  - the regenerated `resources/`;
  - `infra/databricks/project/legacy.tf`, if its `moved` block still resolves (check it with `terraform validate`);
  - AGENTS.md: the module map row for `sources.open_meteo` is removed.
- Test:
  - `tests/spark/test_open_meteo_job.py`: `test_weather_job_is_idempotent` and `test_bad_payload_fails_and_keeps_earlier_files`;
  - in `test_generate_jobs.py` or `test_orchestrator.py`: `test_new_jobs_run_after_old_sources_and_before_conformed` and `test_run_after_an_unconverted_mart_table_fails`.

- [ ] **Step 1: Write the failing tests** named above.
- [ ] **Step 2: Write the notebooks.** Port the logic from the Python files before deleting them.
- [ ] **Step 3: Run the checks.** Run `make check` and `JAVA_HOME=$HOME/.local/opt/jdk17 make test-spark`. Expected: all pass, and the drift test proves the declared columns equal today's.
- [ ] **Step 4: Run in dev.**
  - Before the deploy, record the row counts of the three tables in dev.
  - Then `make deploy ENV=dev`, and run the job `open_meteo` in dev.
  - After: `SUCCESS`, the same counts (no new days, so nothing new), and `dq_checks` passes.
  - If the dev volume conflicts, stop and report.
- [ ] **Step 5: Commit.** `refactor(open_meteo): convert the weather source into jobs/open_meteo`

### Task 3: Rollout (Vitor and the coordinator)

- **The coordinator:** runs `make tf-plan-project ENV=staging` and `ENV=prod`. Expected: `No changes`, because the volume key `open_meteo` is unchanged.
- **Vitor:**
  - in dev, before the next dev apply: `terraform -chdir=infra/databricks/project state rm 'databricks_volume.this["open_meteo"]'`, after `make tf-plan-project ENV=dev`. The plan guard refuses the destroy, and the volume and its files stay;
  - merge.
- **Staging:** the pipeline runs `source_m5`, then `open_meteo`, conformed and the mart, then `dq_checks` with no drift. `SUCCESS`.
- **Then:** tag, and Vitor approves prod.
- **Known side effect, accepted for now:** in prod, a manual pipeline run updates `silver.sales_daily`, so the `open_meteo` trigger also fires once about 8 minutes later. It finds no new days, and it's idempotent.
