# Convert conformed Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `conformed/` becomes `jobs/conformed_dimensions/`: the same three dimensions, built by plain SQL steps. This is the third conversion toward v1.0.0; only `datamarts/stockout_risk` stays old-style afterwards.

**Architecture:**
- **Steps:** `01_dim_date.sql`, `02_dim_store.sql`, `03_dim_item.sql` and `04_tags.sql` are today's SQL files moved with `git mv`, unchanged. None uses `:as_of_date`, so the generator passing only `:catalog` is enough.
- **Settings:** `run_after` lists the silver tables the files read: `silver.calendar_days`, `silver.items`, `silver.stores`.
- **Wiring removed:** the `conformed/` package, `job.yml`, AGENTS.md, `SQL_FOLDERS` in discovery, `module-name`, the bundle include and sync entries, the CODEOWNERS line, the orchestrator special case and the generator's "convert conformed first" rule.

**Spec:** `docs/superpowers/specs/2026-11-30-simple-jobs-design.md`; pattern: `2026-11-30-convert-m5.md`.

## Global Constraints

- **Same objects:** `conformed.dim_date`, `dim_store` and `dim_item` keep their columns, types and comments. A test pins the columns and the owner `jobs.conformed_dimensions`.
- **Same job key:** `conformed_dimensions`, so the bundle updates the existing job in place. Task keys change (`dim_date`, `dim_store`, `dim_item`, `tags`); the job gains the `run_after` trigger and the generator's retry.
- **Checks:** the staging `dq_checks` drift check passes; `make tf-plan-project ENV=staging|prod` shows `No changes`.
- **Order:** the orchestrator runs the jobs in `run_after` order (`m5`, then `conformed_dimensions` and `open_meteo`), then the marts, then `dq_checks`.
- **Repo rules:** no push, no Terraform apply, no `--no-verify`, no AI trailers, `make check` before the commit. NAMING.md is not edited by agents.

### Task 1: Convert, delete, document

**Files:**
- Create: `jobs/conformed_dimensions/settings.yml`; move the four SQL files in.
- Delete: `conformed/`.
- Modify: `lakehouse/tasks/discovery.py` (drop `SQL_FOLDERS`), `scripts/orchestrator.py`, `scripts/generate_jobs.py`, their tests, `tests/spark/conftest.py`, `tests/test_codeowners.py`, `tests/sql/test_tag_coverage.py`, `lakehouse/tasks/tests/test_cli.py` (column drift pin), `pyproject.toml`, `databricks.yml`, `.github/CODEOWNERS`, `resources/` (`make jobs`), docs (DECISIONS #80, README, RUNBOOK, DESIGN, GOVERNANCE, AGENTS.md, `ADDING_A_JOB.md`, module AGENTS.md files).

- [ ] **Step 1: Move and delete.**
- [ ] **Step 2: Update the wiring and the tests.**
- [ ] **Step 3: `make jobs`, `make check`, `make test-spark`, `make tf-check`.**
- [ ] **Step 4: Dev.** Record the counts of the three dimensions, `make deploy ENV=dev`, run `conformed_dimensions` once. Expected: `SUCCESS`, the same counts.
- [ ] **Step 5: Commit.** `refactor(conformed): convert the conformed dimensions into jobs/conformed_dimensions`

### Task 2: Rollout (Vitor and the coordinator)

1. Plans: staging and prod `No changes`.
2. Pull request, merge, staging pipeline `SUCCESS` with no drift.
3. The tag, then Vitor approves.
