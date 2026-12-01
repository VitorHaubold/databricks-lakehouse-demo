# Convert stockout_risk, and v1.0.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:**
- **The last conversion:** `datamarts/stockout_risk` becomes `jobs/stockout_risk/`.
- **Then v1.0.0:** delete the old structure (the `datamarts/` package, the bronze and silver engines, and the per-module plumbing), and tag `v1.0.0`.

**Architecture:**
- **The mart job:** the gold SQL facts and view move unchanged as numbered SQL steps. The simulation becomes a linear notebook step, `01_simulate_inventory.ipynb`.
- **The mart's own gold checks** (stale gold, the risk row count against the series count) become a linear notebook step, `09_gold_checks.ipynb`, that raises `RuntimeError`.
- **The platform's `dq_checks`** stays a wheel task in the orchestrator, run last. It checks this run's rule results, schema drift against every job's declarations, and the consumer contract. It moves into `lakehouse/`, the shared platform.
- **The consumer contract:** `contract.json` moves to `jobs/stockout_risk/contract.json`, and discovery reads `jobs/*/contract.json`.
- **The example queries** move to `jobs/stockout_risk/analysis/`. The generator ignores subfolders.

**Spec:** `docs/superpowers/specs/2026-11-30-simple-jobs-design.md`, plus the m5 and conformed conversion plans.

**DECISION (built as option 1, matching Vitor's M5 and open_meteo answers; merge waits for his confirmation):** where the (s, S) simulation goes. It's 176 lines of pandas with 7 unit tests, run once per store and item through `applyInPandas`, which, like `foreachBatch`, requires a function.
1. **Inline:** the notebook defines one `simulate_series(pdf)` function, and the style test also allows that name. The unit tests are dropped.
2. **Inline with a test:** as option 1, and the unit tests become a local notebook test.
3. **A library module:** the simulation stays a tested module in `lakehouse/` that the notebook imports.

## Global Constraints

- **Same objects:** every mart table and view keeps its name, columns, types, comments and tags:
  - `silver.sim_inventory_daily`, `silver.sim_purchase_orders`;
  - the `fact_*` tables;
  - `vw_stockout_risk_latest`;
  - `fact_stockout_risk_store`.
- **The app's contract is unchanged,** and the frontend keeps working.
- **Checks:**
  - the job key stays `mart_stockout_risk`, so the bundle updates it in place;
  - staging `dq_checks` passes;
  - the Terraform plans show `No changes`, except for whatever the deletion task deliberately removes.
- **Style:** notebooks are linear (see `tests/test_job_notebook_style.py`), and SQL steps are unchanged.
- **Repo rules:** as in the earlier conversion plans.

## Review Focus

1. **The simulation's output is identical.** The row counts and the sum of closing units of `sim_inventory_daily` and `sim_purchase_orders` in dev are the same before and after.
2. **`dq_checks` still fails** on a drifted column, a broken contract, a failed rule, stale gold and a wrong risk row count. Each of these is pinned by a test.
3. **`sql/analysis` queries:** the analysis test still runs them.
4. **After the deletion:** `lakehouse/` has only `config`, `quality` (checks and helpers), `runtime` (`log_run`) and `tasks` (`dq_checks`). The import-linter contracts and the module map match.
5. **The app:** `npm run check` passes, and the app reads `vw_stockout_risk_latest` in dev.

---

### Task 1: `jobs/stockout_risk/` (after Vitor's decision)
- The steps are `01_simulate_inventory.ipynb`, then `02..07` (the SQL facts and the view, renumbered from `04..09`), `08_fact_stockout_risk_store.ipynb`, `09_gold_checks.ipynb` and `10_tags.sql`, plus `settings.yml` with `run_after` set to the silver and conformed tables it reads.
- `dq_checks` moves into `lakehouse.tasks` or `lakehouse.quality`. Discovery reads `jobs/*/contract.json`.
- `datamarts/stockout_risk/` is deleted.
- Then the dev run (one per job), the plans, a PR, staging, and a tag.

### Task 2: Delete the old structure, then v1.0.0
- **Delete:**
  - the `datamarts/` package and `lakehouse.bronze`;
  - `lakehouse.silver`, unless something is still left;
  - `TASKS` and `CHECK_TASKS` discovery, reduced to `dq_checks`;
  - `MODULE_TEMPLATE.md`, if it's obsolete;
  - the "existing jobs" section of the guide;
  - `orchestrator.py`, which is folded into `generate_jobs`, if that's simpler.
- **Update:** the module map, `AGENTS.md`, the README roadmap ("v1.0: done") and DESIGN.
- **Release:** a PR, staging, then tag `v1.0.0`. Remind Vitor to restore the prod reviewer.
