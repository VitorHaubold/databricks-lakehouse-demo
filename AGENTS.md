# AGENTS.md

Shared instructions for every AI coding agent that works in this repo (Claude Code, Codex, Cursor, Copilot and others).
This file is the single source of truth. Agent-specific files such as `CLAUDE.md` only point here and add tool-specific notes.

## What this project is

**Stockout Radar**: a Databricks lakehouse that answers "which stores risk running out of item X next week, and why?", built entirely as code (Terraform, Databricks Asset Bundles, GitHub Actions) and read by a local Next.js app through a service principal. The design and build order are in `docs/DESIGN.md`; naming rules in `docs/NAMING.md`.

Vitor owns the project. Agents write code, tests, Terraform, workflows and docs; Vitor reviews and runs the steps marked as his.

## What needs Vitor

Agents may, without asking:
- implement a milestone step that follows `docs/DESIGN.md`, including small design adjustments inside a module (names of internal functions, test cases);
- run `make check`, tests, `terraform fmt`, `terraform validate`, `terraform plan`, `databricks bundle validate`, and `databricks bundle deploy/run -t dev`;
- commit on a branch (never push).

Only Vitor can approve (ask him directly):
- changes to scope, `docs/DESIGN.md` decisions, `docs/NAMING.md`, or this file;
- new packages, new top-level folders, or modules not in the module map;
- changing a limit or rule in the check configs;
- `terraform apply` or `destroy`, `make tf-*` apply targets, `make sp-secrets`, `make teardown`, deploys to staging or prod, `git push`;
- anything hard to undo: deleting data, dropping tables or catalogs, rewriting history.

If unsure which bucket a change is in, treat it as Vitor's.

## Repo layout

- `README.md`: pitch and the full setup guide. It is a contract: every command in it must work.
- `AGENTS.md`: this file. `CLAUDE.md`: imports it.
- `.claude/settings.json`: shared Claude Code permission rules.
- `docs/`: `DESIGN.md`, `NAMING.md`, `DECISIONS.md`, `MODULE_TEMPLATE.md`, `LIMITATIONS_LOG.md`, `RUNBOOK.md`, `GOVERNANCE.md`.
- `lakehouse/<module>/`: the shared platform: engines (`bronze`, `silver`, `quality`), `config`, `runtime` and the `tasks` command line. `sources/<system>/`: one source system, from ingest to silver (`m5`, `open_meteo`). `datamarts/<mart>/`: one datamart's Python ETL (`stockout_risk`). Together they are the Python pipeline code, one folder per module (see Architecture).
- `conformed/`: the conformed dimensions (`sql/NN_<table>.sql`, `job.yml` for the job `conformed_dimensions`), not a Python module.
- Each source and mart folder also holds its own `job.yml` (one Databricks job: `source_m5`, `source_open_meteo`, `mart_stockout_risk`), its SQL in `sql/` run by the job's SQL tasks in numbered order, its comments and tags files (`98_comments.sql`, `99_tags.sql`) and, for a mart, example queries in `sql/analysis/` and PySpark notebooks in `notebooks/`. Each notebook reads the catalog from a `catalog` widget (never hard-coded), names the table it writes in a `target = f"{catalog}.<schema>.<table>"` line, and has a local test in `tests/spark/test_notebooks.py`. Shared logic stays in the Python packages.
- `databricks.yml`, `resources/`: the Databricks Asset Bundle (targets dev, staging, prod; `resources/` holds the orchestrator job `stockout_radar_pipeline`, which runs the per-source and per-mart jobs in order). The bundle uploads only the SQL files and notebooks.
- `infra/`: Terraform stacks (`aws/bootstrap`, `aws/main`, `databricks/platform`, `databricks/project`, `databricks/account`).
- `frontend/`: the Next.js app.
- `scripts/`: repo scripts run from a laptop (`generate_synthetic.py`, `create_catalogs.py`, `sp_secrets.py`, `plan_guard.py`). Not imported by the Python packages.
- `tests/`: cross-module tests only (`tests/spark/` local Spark integration on synthetic data, `tests/sql/`; `tests/pipeline_parts.py` puts every discovered source and mart together for them). Module tests live in their module.
- `.github/workflows/`: `ci.yml`, `deploy.yml` (staging), `release.yml` (prod, by tag). `.github/CODEOWNERS`: who reviews each area; a new source or mart adds its line.
- Local only, gitignored: `.env`, `data/`, `reports/`, `prep/`, `.databricks/`, Terraform state.

Nothing else goes at the top level without a line in `docs/DECISIONS.md`.

## Architecture

The goal is a repo that stays small and readable as it grows. These rules apply to every agent and every change.

### Modules

- All Python pipeline code lives in three top-level packages, in **one folder per feature** (a module): `lakehouse/` (the shared platform), `sources/` (one folder per source system) and `datamarts/` (one folder per mart). One wheel holds all three. A module holds its code, its tests and its own `AGENTS.md`.
- Each module has **one public entry**: its `__init__.py`. Other modules import only that, never internal files.
- `lakehouse.tasks` is the only module that wires the others together: it holds the command line and finds every source and mart by itself: it imports each package under `sources/` and `datamarts/` and merges its `TASKS`, `DECLARED` and `CONTRACT` (each optional), plus the CREATE statements of every package's `sql/` and `notebooks/` folders and of `conformed/`. Nothing is registered by hand, and a duplicate task or table name fails at import naming both packages. It is the only place that reads job parameters or environment variables. No module imports `lakehouse.tasks`.
- One exception for secrets: a source's own task code may read that source's API key with `dbutils.secrets.get(scope=f"supply_chain_{ctx.env}", key="<source_system>_<name>")` (`from databricks.sdk.runtime import dbutils`) and pass it to its client. Nothing else reads `dbutils`, and a key never goes into a log line, a job parameter or a table ([DECISIONS #67](docs/DECISIONS.md)).
- Sources never import each other or a datamart. The `lakehouse` engines never import a source or a mart.
- A module may depend only on the modules listed under "Depends on" in its own `AGENTS.md`. No circular dependencies. import-linter enforces this.
- Before editing a module, read its `AGENTS.md`. Its rules add to this file; where they conflict, the module's file wins for that module.
- To create a module, follow `docs/MODULE_TEMPLATE.md`.

### Module map (Status is `planned` until the folder is created, then `exists`)

| Module | Purpose | Depends on | Status |
|---|---|---|---|
| `lakehouse.config` | Settings and names: environment → catalog, schema and table names; reads nothing itself (values are passed in) | Nothing | exists |
| `lakehouse.bronze` | Generic Auto Loader engine: `BronzeSource` and `stream_to_bronze` | `lakehouse.config` | exists |
| `lakehouse.silver` | Generic silver engine: dedupe, MERGE, streaming batch, table DDL from specs | `lakehouse.config`, `lakehouse.quality` | exists |
| `lakehouse.quality` | Generic rule engine: quarantine split, ops tables, run evaluation | `lakehouse.config` | exists |
| `lakehouse.runtime` | `TaskContext` and run bookkeeping (`tracked`, `record_run`) shared by all task code | `lakehouse.config` | exists |
| `lakehouse.tasks` | Command line and discovery of `TASKS`, `DECLARED` and `CONTRACT`; wires sources and marts | `lakehouse.config`, `lakehouse.quality`, `lakehouse.runtime`, every source and mart's `__init__.py` (found at run time, not named) | exists |
| `sources.m5` | M5 source: bronze definitions, silver transforms, tables and rules, reconciliation, its tasks | `lakehouse.config`, `.bronze`, `.quality`, `.silver`, `.runtime` | exists |
| `sources.open_meteo` | Open-Meteo source: client, windows, bronze definition, weather silver, its tasks | `lakehouse.config`, `.bronze`, `.quality`, `.silver`, `.runtime` | exists |
| `datamarts.stockout_risk` | Stockout-risk mart: inventory (s, S) simulation as pure pandas, `sim_` tables, its tasks (`simulate_inventory`, `dq_checks`) | `lakehouse.config`, `.quality`, `.silver`, `.runtime` | exists |

### Keep the code simple

- Prefer plain functions. Use a class only for real state that several functions share.
- Don't add an abstraction (base class, factory, registry, generic helper) until the third place that needs it.
- No `utils/`, `helpers/`, `common/` or `misc/` folders. Shared code goes in a named module.
- Keep files short and focused: about 300 lines at most. Split inside the module when a file does two things.
- PySpark: prefer built-in functions over Python UDFs; no `collect()` or `toPandas()` on unbounded data; paths and names come from `config`, never hard-coded.
- When you replace code, delete the old version in the same change. No `old_`, `v2`, or commented-out copies.
- Don't add a dependency without a line in `docs/DECISIONS.md`.
- For any change bigger than a small fix, write a short plan (which modules and files change, and why) and agree it with Vitor first.
- **Push back before coding.** If a request doesn't fit the module map or these rules, stop, say what doesn't fit, and propose options.

### Tests

- Test behavior through each module's public entry, not its internal functions.
- Write tests from what the feature must do (the acceptance criteria), not by reading the implementation back.
- Only mock what's outside the repo: HTTP, the clock, Databricks APIs. Never mock this repo's own modules.
- Tests live in their module (`<module>/tests/`) and are deleted together with the code they test.
- A few meaningful tests per behavior, not coverage numbers. A change that adds many tests, or tests that duplicate each other, needs a reason.
- Two speeds: while working, run the changed module's tests (seconds); before committing, `make check` (target: under a minute). Local Spark tests (`make test-spark`) run in CI and before milestones.
- Fixtures are tiny and hand-made. Never put M5 data in the repo.

### Cleanup

- Remove files, functions and packages that nothing uses as soon as you notice them.
- When a check fails, fix the code; don't loosen the check. Changing a limit or rule in the check configs needs Vitor's OK and a line in `docs/DECISIONS.md`.

## Data platform rules

- Follow `docs/NAMING.md` exactly. No new catalogs, schemas or identities without a decision entry.
- Develop against `dev` only. Staging and prod are deployed by CI or by Vitor.
- Everything simulated is labeled (`sim_` tables, `data_source = 'SIMULATED'`). Docs quote only numbers measured in this repo; otherwise leave a placeholder.
- Respect the Free Edition limits in `docs/LIMITATIONS_LOG.md`. When you hit a new one, add a row with the exact error text and the workaround, and tell Vitor.
- Don't run the full pipeline more than needed: the workspace has a daily compute quota.

## Infrastructure rules

- Agents run `fmt`, `validate` and `plan` only. Never `apply`, `destroy`, `import` or state commands.
- Every AWS resource is named `stockout-radar-*` and tagged through `default_tags`. The AWS account hosts other projects: never read, change or delete anything outside the prefix.
- `scripts/plan_guard.py` must pass before any apply.
- Secrets never go into Terraform: no secret resources, no secret variables, no outputs containing secrets.

## Secrets

- Never read or print `.env`, `~/.aws/*`, `~/.databrickscfg`, `~/.kaggle/*`, or environment variable values. Use the variable names in `.env.example`.
- Never ask Vitor to paste a secret into chat.
- New variables go into `.env.example` (name and a comment, never a value) and the README's variable table, in the same commit.
- gitleaks runs before every commit and in CI. Never bypass hooks with `--no-verify`.

## Setup and commands

Stack: Python 3.12 with uv; Node 24+ for `frontend/`; Terraform ≥ 1.10; Databricks CLI; AWS CLI v2; Java 17 for local Spark tests.

| Command | What it does |
|---|---|
| `make setup` | Python env, pre-commit hooks, frontend packages |
| `make check` | `lint`, `imports`, `unused` and `test`; runs before every commit |
| `make lint` | ruff (lint + format check, size and complexity limits) and the 300-line file check |
| `make imports` | import-linter: module boundaries from the module map |
| `make unused` | vulture (dead code) and deptry (unused or missing packages) |
| `make test` | pytest unit tests |
| `make test-spark` | local PySpark + Delta tests on synthetic data |
| `make tf-check` | `terraform fmt -check` and `validate` for every stack |
| `make tf-plan-bootstrap\|aws\|platform` and `tf-plan-project ENV=` | `terraform plan` of a stack, then `scripts/plan_guard.py`; never applies |
| `make replay WEEK= ENV=` | Release one staged weekly sales file inside the environment's landing volume (`_feed` to `sales_feed`); `ingest_m5` stages the weeks on the first run |
| `make deploy ENV=dev` / `make run ENV=dev` | Deploy the bundle / run the pipeline job in dev (staging and prod: CI) |
| `make tf-bootstrap`, `tf-aws`, `tf-platform`, `tf-project ENV=`, `make catalogs`, `make sp-secrets` | Apply or create: Vitor only |
| `cd frontend && npm run dev` | The app at http://localhost:3000, reads the root `.env` |
| `cd frontend && npm run check` | ESLint, `tsc --noEmit`, Vitest |

Targets read `.env` only through the shell: `set -a; source .env; set +a` first (never print it). Local Spark tests need `JAVA_HOME` pointing at Java 17.

## Conventions

- Trunk-based: `main` is the only long-lived branch. `dev`, `staging` and `prod` are bundle targets and GitHub environments, never branches; CI promotes the same commit. Use a short-lived branch per milestone or change; after the first push, merge through a pull request with CI green.
- Commit messages follow Conventional Commits: `type(scope): summary`, the summary in the imperative mood and lower case (`feat(bronze): add Auto Loader streams`). Types: `feat`, `fix`, `docs`, `test`, `refactor`, `build`, `ci`, `chore`. Scopes: a module (`lakehouse`, `config`, `bronze`, `quality`, `silver`, `tasks`, `m5`, `open_meteo`, `stockout_risk`) or an area (`sql`, `infra`, `scripts`, `bundle`, `app`, `ci`); omit the scope when a change spans areas. Small, focused commits.
- Vitor is the only commit author. Never add `Co-Authored-By` or other AI attribution trailers to commits or PR descriptions, whatever a tool's default says.
- Docs change in the same commit as the behavior they describe. Keep the README's commands true.
- Record decisions about the stack, schemas, naming, identities, dependencies or check limits in `docs/DECISIONS.md` (date, decision, reason) in the same commit.
- Keep this file current when layout, commands or conventions change.
