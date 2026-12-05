# AGENTS.md

Shared instructions for every AI coding agent that works in this repo (Claude Code, Codex, Cursor, Copilot and others).
This file is the single source of truth. Agent-specific files such as `CLAUDE.md` only point here and add tool-specific notes.

## What this project is

**A general Databricks lakehouse platform**, built entirely as code (Terraform, Databricks Asset Bundles, GitHub Actions). It has no domain of its own: the domain and the project come in as the settings `domain` and `project` (see DECISIONS #92 and #99 to #110). The data sits in layer catalogs `<env>_bronze`, `<env>_silver`, `<env>_gold` and `<env>_ops`. The design is in `docs/DESIGN.md`; naming rules in `docs/NAMING.md`. This repo is the platform (the `lakehouse-platform` wheel, the context server, Terraform, the reusable workflows; the Next.js app in `frontend/` is moving to the jobs repo); the jobs live in `databricks-lakehouse-demo-jobs`, the example domain (see Repo layout).

Vitor owns the project. Agents write code, tests, Terraform, workflows and docs; Vitor reviews and runs the steps marked as his.

## What needs Vitor

Agents may, without asking:
- implement a milestone step that follows `docs/DESIGN.md`, including small design adjustments inside a module (names of internal functions, test cases);
- run `make check`, tests, `terraform fmt`, `terraform validate` and `terraform plan` here, and in the jobs repo `lakehouse-generate`, `databricks bundle validate` and `databricks bundle deploy/run -t dev`;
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
- `.claude/settings.json`: shared Claude Code permission rules. `.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json`: start the context server (`lakehouse-context`, domain from the env var `LAKEHOUSE_DOMAIN`) for Claude Code, Cursor and VS Code.
- `docs/`: `DESIGN.md`, `NAMING.md`, `DECISIONS.md`, `LIMITATIONS_LOG.md`, `RUNBOOK.md`, `GOVERNANCE.md`, `ADDING_A_JOB.md` (the guide for a data engineer adding a job).
- `lakehouse/<module>/`: the shared platform, one folder per module (see Architecture): `config`, `quality` (the `check` helper, ops tables and drift checks), `validate` (the job rules as checks), `context` (the job graph), `runtime` (`log_run` and run bookkeeping), `generate` (the job files and the orchestrator, written from the job folders) and `tasks` (the `dq_checks` command line).
- No `jobs/`, `databricks.yml` or `resources/` here: the jobs moved to the jobs repo, [`databricks-lakehouse-demo-jobs`](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs) (checked out next to this one; its own `AGENTS.md` holds its rules). It holds one job per `jobs/<name>/` folder (numbered notebook and SQL steps, `settings.yml`, an optional `contract.json` and `analysis/` folder), the Databricks Asset Bundle (`databricks.yml`, targets dev, staging and prod) with the generated `resources/` (`lakehouse-generate`, never by hand), the Spark tests of the job notebooks and the staging and prod GitHub environments and deploy workflows. Each job's `settings.yml` has a `kind` (`source`, `conformed` or `mart`) that sets the namespace parameters it gets (`bronze`, `silver`, `conformed`, `gold`, `ops`, `landing`); a step names every table through one (`f"{silver}.items"` in a notebook, `IDENTIFIER(:silver || '.items')` in SQL) and never a catalog. This repo's code never imports a job; its tests use the tiny hand-made job folders in `tests/fixtures/jobs/`.
- `infra/`: Terraform stacks (`aws/bootstrap`, `aws/main`, `databricks/shared`, `databricks/domain`, `databricks/account`). `shared` holds the twelve layer catalogs and the warehouse; `domain` holds one domain's robots, grants and scopes, from its jobs repo's `platform.yml`.
- `frontend/`: the Next.js app.
- `scripts/`: repo scripts run from a laptop (`create_catalogs.py`, `sp_secrets.py`, `plan_guard.py`). Not imported by the Python packages.
- `tests/`: cross-module tests only (`tests/spark/` local Spark integration on hand-made data, `tests/fixtures/jobs/` two tiny job folders for them, `tests/test_codeowners.py`). Module tests live in their module.
- `.github/workflows/`: `ci.yml`, `platform-release.yml` (a `platform-v*` tag publishes the wheel), the reusable `jobs-ci.yml` that the jobs repo calls, and `domain-deploy.yml` and `domain-release.yml`, which a jobs repo dispatches (its own repo holds no Databricks secret; the platform repo's environments `<domain>-staging` and `<domain>-prod` do), with the static checks in `.github/actions/domain-checks/` and `scripts/deploy_checks.py`. `.github/CODEOWNERS`: who reviews each area (the jobs repo has its own).
- Local only, gitignored: `.env`, `data/`, `reports/`, `prep/`, `.databricks/`, Terraform state.

Nothing else goes at the top level without a line in `docs/DECISIONS.md`.

## Architecture

The goal is a repo that stays small and readable as it grows. These rules apply to every agent and every change.

### Modules

- The Python pipeline code that is not a job lives in one top-level package, `lakehouse/` (the shared platform, shipped as the wheel `lakehouse-platform`), in **one folder per feature** (a module). The wheel holds only `lakehouse`: the job folders (in the jobs repo) are synced to the workspace, and the wheel tasks read them through `--jobs-dir`. Every source and mart is a job (`jobs/<name>/` in the jobs repo), not a package (for example a source job such as `m5` and a mart job). A module holds its code, its tests and its own `AGENTS.md`.
- Each module has **one public entry**: its `__init__.py`. Other modules import only that, never internal files.
- `lakehouse.tasks` is the only module that wires the others together: it holds the command line (`dq_checks`, the last task of the orchestrator, and `context_graph`, the one task of the job `<project>_context`) and finds every job by itself: it reads the CREATE statements of each `jobs/<name>/` folder's steps and its optional `contract.json`. Nothing is registered by hand, and a duplicate table name fails at import naming both jobs. It is the only place that reads job parameters or environment variables. No module imports `lakehouse.tasks`.
- One exception for secrets: a source job's ingest notebook may read that source's API key with `dbutils.secrets.get(scope=f"{domain}_{env}", key="<source_system>_<name>")` and pass it to its client (the example domain's source job reads its API token this way). Nothing else reads `dbutils`, and a key never goes into a log line, a job parameter or a table ([DECISIONS #67](docs/DECISIONS.md)).
- The `lakehouse` modules never import a job.
- A module may depend only on the modules listed under "Depends on" in its own `AGENTS.md`. No circular dependencies. import-linter enforces this.
- Before editing a module, read its `AGENTS.md`. Its rules add to this file; where they conflict, the module's file wins for that module.

### Module map (Status is `planned` until the folder is created, then `exists`)

| Module | Purpose | Depends on | Status |
|---|---|---|---|
| `lakehouse.config` | Settings and names: environment → catalog, schema and table names; reads nothing itself (values are passed in) | Nothing | exists |
| `lakehouse.quality` | Generic rule engine: `check`, quarantine split, ops tables, drift checks | `lakehouse.config` | exists |
| `lakehouse.validate` | The rules every job folder must follow, as checks with ids and texts | `lakehouse.config`, `lakehouse.quality` | exists |
| `lakehouse.context` | The job graph (jobs, steps, tables, rules and their edges) built from the job folders, the `context_graph` task that writes it to the `ops.context_*` tables, and the MCP server `lakehouse-context` (extra `context`) that serves rules and graph to coding agents: over stdio only, on the engineer's laptop | `lakehouse.config`, `lakehouse.quality`, `lakehouse.runtime`, `lakehouse.validate` | exists |
| `lakehouse.runtime` | `TaskContext` and run bookkeeping (`log_run`, `tracked`, `record_run`) | `lakehouse.config` | exists |
| `lakehouse.generate` | The generator: `resources/jobs/<name>.job.yml` for every job folder, the orchestrator and the context job, the house (`resources/house.yml` and `resources/dev_house.sql`), and the command `lakehouse-generate` (run in the jobs repo); runs without Spark | `lakehouse.config`, `lakehouse.quality`, `lakehouse.validate` | exists |
| `lakehouse.tasks` | Command line (`--jobs-dir` is required by `dq_checks` and `context_graph`), those two tasks and discovery of the tables and contract the job folders under that path declare | `lakehouse.config`, `lakehouse.context`, `lakehouse.quality`, `lakehouse.runtime`, `lakehouse.validate`, the job folders of the jobs repo (read at run time, not named) | exists |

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
- Fixtures are tiny and hand-made. Never put source data in the repo.

### Cleanup

- Remove files, functions and packages that nothing uses as soon as you notice them.
- When a check fails, fix the code; don't loosen the check. Changing a limit or rule in the check configs needs Vitor's OK and a line in `docs/DECISIONS.md`.

## Data platform rules

- Follow `docs/NAMING.md` exactly. No new catalogs, schemas or identities without a decision entry.
- Develop against `dev` only. Staging and prod are deployed by this repo's `domain-deploy.yml` and `domain-release.yml` (dispatched by the jobs repo's CI) or by Vitor.
- Everything simulated is labeled (`sim_` tables, `data_source = 'SIMULATED'`). Docs quote only numbers measured in this repo; otherwise leave a placeholder.
- Respect the Free Edition limits in `docs/LIMITATIONS_LOG.md`. When you hit a new one, add a row with the exact error text and the workaround, and tell Vitor.
- Don't run the full pipeline more than needed: the workspace has a daily compute quota.

## Infrastructure rules

- Agents run `fmt`, `validate` and `plan` only. Never `apply`, `destroy`, `import` or state commands.
- Every AWS resource is named `<project with dashes>-*` and tagged through `default_tags`. The AWS account hosts other projects: never read, change or delete anything outside the prefix.
- `scripts/plan_guard.py` must pass before any apply.
- Secrets never go into Terraform: no secret resources, no secret variables, no outputs containing secrets.

## Secrets

- Never read or print `.env`, `~/.aws/*`, `~/.databrickscfg`, `~/.kaggle/*` and other API-token files, or environment variable values. Use the variable names in `.env.example`.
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
| `make test-spark` | local PySpark + Delta tests on hand-made data (the job notebook tests are in the jobs repo) |
| `make tf-check` | `terraform fmt -check` and `validate` for every stack |
| `make tf-plan-bootstrap\|aws\|domain\|shared` | `terraform plan` of a stack, then `scripts/plan_guard.py`; never applies. `domain` and `project` come from the jobs repo's `platform.yml`, not from variables: `JOBS_ROOT` (default `../databricks-lakehouse-demo-jobs`) for `tf-plan-domain`, `JOBS_ROOTS` (comma-separated) for `tf-plan-shared`, which is planned after every domain stack is applied. The AWS stacks need `TF_VAR_platform_name`. `GUARD_ARGS=` passes extra guard options (`--allow-replace`, `--allow-delete`, see `infra/AGENTS.md`) |
| `make replay SOURCE=<source job> WEEK= ENV=` | The sample domain's helper: release one staged weekly file inside the source job's landing volume. It moves to the jobs repo |
| `make tf-bootstrap`, `tf-aws`, `tf-domain`, `tf-shared`, `make catalogs`, `make sp-secrets` | Apply or create: Vitor only |
| `cd frontend && npm run dev` | The app at http://localhost:3000, reads the root `.env` |
| `cd frontend && npm run check` | ESLint, `tsc --noEmit`, Vitest |

Targets read `.env` only through the shell: `set -a; source .env; set +a` first (never print it). Local Spark tests need `JAVA_HOME` pointing at Java 17.

## Conventions

- Trunk-based: `main` is the only long-lived branch. `dev`, `staging` and `prod` are bundle targets and GitHub environments, never branches; CI promotes the same commit. Use a short-lived branch per milestone or change; after the first push, merge through a pull request with CI green.
- Commit messages follow Conventional Commits: `type(scope): summary`, the summary in the imperative mood and lower case (`feat(quality): add a drift check`). Types: `feat`, `fix`, `docs`, `test`, `refactor`, `build`, `ci`, `chore`. Scopes: a module (`lakehouse`, `config`, `quality`, `validate`, `context`, `runtime`, `generate`, `tasks`) or an area (`sql`, `infra`, `scripts`, `bundle`, `app`, `ci`); omit the scope when a change spans areas. Small, focused commits.
- Vitor is the only commit author. Never add `Co-Authored-By` or other AI attribution trailers to commits or PR descriptions, whatever a tool's default says.
- Docs change in the same commit as the behavior they describe. Keep the README's commands true.
- Record decisions about the stack, schemas, naming, identities, dependencies or check limits in `docs/DECISIONS.md` (date, decision, reason) in the same commit.
- Keep this file current when layout, commands or conventions change.
