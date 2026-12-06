# AGENTS.md

Instructions for any AI coding agent working in this repo. This file is the single source of truth; each module and area also has its own `AGENTS.md` with rules that add to it (the nearer file wins).

## What this project is

A general Databricks lakehouse platform, built as code (Terraform, Databricks Asset Bundles, GitHub Actions). It has no domain of its own: a domain and a project arrive through the `platform.yml` of a jobs repo. Design: `docs/DESIGN.md`; naming: `docs/NAMING.md`; decisions: `docs/DECISIONS.md`.

This repo is the platform: the `lakehouse-platform` wheel, the context server, Terraform and the reusable workflows. The jobs live in the sample-domain repo [`databricks-lakehouse-demo-jobs`](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs) (checked out next to this one; its `AGENTS.md` holds its rules).

## What needs the maintainer

Agents may, without asking:
- implement a step that follows `docs/DESIGN.md`, including small design adjustments inside a module (names of internal functions, test cases);
- run `make check`, tests, `terraform fmt`, `validate` and `plan` here, and in the jobs repo `lakehouse-generate`, `databricks bundle validate` and `databricks bundle deploy/run -t dev`;
- commit on a branch (never push).

Only the maintainer approves:
- changes to scope, `docs/DESIGN.md` decisions, `docs/NAMING.md`, or this file;
- new packages, new top-level folders, or modules not in the module map;
- changing a limit or rule in the check configs;
- `terraform apply` or `destroy`, the `make tf-*` apply targets, `make catalogs`, `make sp-secrets`, `make teardown`, deploys to staging or prod, `git push`;
- anything hard to undo: deleting data, dropping tables or catalogs, rewriting history.

Configure your agent tool to block `terraform apply/destroy`, secret creation, force pushes and pushes to `main`; a person runs those. If unsure which bucket a change is in, treat it as the maintainer's.

## Repo layout

- `lakehouse/<module>/`: the shared platform, one folder per module (see Architecture). Each holds its code, `tests/` and `AGENTS.md`.
- `infra/`: Terraform stacks `aws/bootstrap`, `aws/main`, `databricks/shared`, `databricks/domain` and `databricks/account` (code only, never applied).
- `scripts/`: laptop and CI scripts (`plan_guard.py`, `bundle_guard.py`, `deploy_checks.py`, `create_catalogs.py`, `sp_secrets.py`); not imported by the packages.
- `tests/`: cross-module tests only: `tests/spark/` (local Spark on hand-made data), `tests/fixtures/jobs/` (two tiny job folders), `tests/test_codeowners.py`.
- `docs/`: `DESIGN.md`, `NAMING.md`, `DECISIONS.md`, `LIMITATIONS_LOG.md`, `RUNBOOK.md`, `GOVERNANCE.md`, `ADDING_A_JOB.md`.
- `.github/workflows/`: `ci.yml`; `platform-release.yml` (a `platform-v*` tag publishes the wheel); `jobs-ci.yml` (reusable, called by the jobs repo's CI); `domain-deploy.yml` and `domain-release.yml` (dispatched by the jobs repo to deploy staging and prod). `.github/CODEOWNERS` lists reviewers.
- `README.md`: the pitch and the setup guide; every command in it must work.
- Local only, gitignored: `.env`, `data/`, `reports/`, `.databricks/`, Terraform state.

Nothing else goes at the top level without a line in `docs/DECISIONS.md`.

## Architecture

### Modules

- The Python code that is not a job lives in one package, `lakehouse/`, in one folder per feature (a module). The wheel holds only `lakehouse`; the job folders live in the jobs repo and are read at run time through `--jobs-dir`. This repo's code never imports a job.
- Each module has one public entry: its `__init__.py`. Other modules import only that.
- `lakehouse.tasks` is the only module that wires the others together and the only one that reads command-line arguments or environment variables (the context server's `main` reads its own options). No module imports `lakehouse.tasks`.
- One exception for secrets: a source job's ingest notebook may read its API key with `dbutils.secrets.get(scope=f"{domain}_{env}", key="<source_system>_<name>")` and pass it to its client. Nothing else reads `dbutils`, and a key never goes into a log line, a job parameter or a table.
- A module may depend only on the modules under "Depends on" in its `AGENTS.md`. No cycles. import-linter (`make imports`) enforces this; read a module's `AGENTS.md` before editing it.

### Module map

| Module | Purpose | Depends on |
|---|---|---|
| `lakehouse.config` | Settings and names: layer catalogs, namespaces by job kind, table ids to full names; reads nothing itself | Nothing |
| `lakehouse.quality` | Rule engine: `check`, quarantine split, ops tables, CREATE parsing, drift checks | `config` |
| `lakehouse.runtime` | `TaskContext` and run bookkeeping (`log_run`, `tracked`, `record_run`) | `config` |
| `lakehouse.validate` | The job-folder rules as checks with ids and texts; `lakehouse-validate` | `config`, `quality` |
| `lakehouse.generate` | Writes the bundle files from the job folders; `lakehouse-generate`; runs without Spark | `config`, `quality`, `validate` |
| `lakehouse.context` | The job graph, its `context_graph` task and the local MCP server `lakehouse-context` (stdio) | `config`, `quality`, `runtime`, `validate` |
| `lakehouse.tasks` | The `lakehouse-task` command line (`dq_checks`, `context_graph`) and discovery of what the job folders declare | `config`, `context`, `quality`, `runtime`, `validate` |

### Adding a module

Agree it with the maintainer first. Then:
1. Create `lakehouse/<module>/` with `__init__.py` (re-exports only what other modules may use), the internal files, `tests/test_<behavior>.py` and an `AGENTS.md` with the headings Purpose, Public entry, Depends on, Must not.
2. Add a row to the module map above and its import-linter contract in `pyproject.toml`.
3. Add a line to `docs/DECISIONS.md`, then run `make check`.

### Keep the code simple

- Prefer plain functions. Use a class only for real state that several functions share.
- Don't add an abstraction (base class, factory, registry, generic helper) until the third place needs it.
- No `utils/`, `helpers/`, `common/` or `misc/` folders; shared code goes in a named module.
- Keep files short: about 300 lines at most (`make lint` checks it).
- PySpark: prefer built-in functions over Python UDFs; no `collect()` or `toPandas()` on unbounded data; names come from `config`, never hard-coded.
- When you replace code, delete the old version in the same change.
- Don't add a dependency without a line in `docs/DECISIONS.md`.
- For a change bigger than a small fix, write a short plan (modules and files, and why) and agree it first.
- Push back before coding: if a request doesn't fit the module map or these rules, say what doesn't fit and propose options.

### Tests

- Test behavior through each module's public entry, written from what the feature must do, not from the implementation.
- Mock only what is outside the repo (HTTP, the clock, Databricks APIs), never this repo's modules.
- Tests live in their module and are deleted with the code they test. A few meaningful tests per behavior.
- Fixtures are tiny and hand-made; never commit source data.
- While working run the changed module's tests; before committing run `make check`. `make test-spark` runs in CI.

### Cleanup

- Remove files, functions and packages that nothing uses as soon as you notice them.
- When a check fails, fix the code; don't loosen the check. Changing a limit or rule in the check configs needs the maintainer's approval and a line in `docs/DECISIONS.md`.

## Data platform rules

- Follow `docs/NAMING.md`. No new catalogs, schemas or identities without a decision entry.
- Develop against `dev` only. Staging and prod are deployed by CI (the jobs repo calls this repo's workflows) or by the maintainer.
- Everything simulated is labeled (`sim_` tables, `data_source = 'SIMULATED'`). Docs quote only numbers measured in this repo.
- Respect the Free Edition limits in `docs/LIMITATIONS_LOG.md`; when you hit a new one, add a row with the exact error text and the workaround.
- Don't run the full pipeline more than needed: the workspace has a daily compute quota.

## Infrastructure rules

- Agents run `fmt`, `validate` and `plan` only. Never `apply`, `destroy`, `import` or state commands.
- Every AWS resource is named `<platform name with dashes>-*` and tagged through `default_tags`. The account hosts other projects: never read, change or delete anything outside the prefix.
- `scripts/plan_guard.py` must pass before any apply.
- Secrets never go into Terraform: no secret resources, variables or outputs.

## Secrets

- Never read or print `.env`, `~/.aws/*`, `~/.databrickscfg`, `~/.kaggle/*` or other token files, or environment variable values. Use the names in `.env.example`.
- Never ask for a secret to be pasted into chat.
- New variables go into `.env.example` (name and comment, never a value) and the README's variable table, in the same commit.
- gitleaks runs before every commit and in CI. Never bypass hooks with `--no-verify`.

## Setup and commands

Python 3.12 with uv; Terraform 1.10 or later; Databricks CLI; AWS CLI v2; Java 17 for local Spark tests. `make help` lists every target.

| Command | What it does |
|---|---|
| `make setup` | Python env and pre-commit hooks |
| `make check` | `lint`, `imports`, `unused` and `test`; runs before every commit |
| `make lint` / `imports` / `unused` | ruff and the file-length check / import-linter / vulture and deptry |
| `make test`, `make test-spark` | unit tests; local PySpark + Delta tests on hand-made data (needs `JAVA_HOME` at Java 17) |
| `make tf-check` | `terraform fmt -check` and `validate` for every stack |
| `make tf-plan-bootstrap\|aws\|domain\|shared` | `terraform plan` of a stack, then `scripts/plan_guard.py`; never applies. `domain` and `shared` read `JOBS_ROOT` (default `../databricks-lakehouse-demo-jobs`) or `JOBS_ROOTS`; `GUARD_ARGS=` passes `--allow-replace` or `--allow-delete` (see `infra/AGENTS.md`) |
| `make tf-bootstrap\|aws\|domain\|shared`, `catalogs`, `sp-secrets`, `teardown` | Apply or create: maintainer only |
| `make replay SOURCE= WEEK= ENV=` | Sample-domain helper: release one staged weekly file into an environment's landing volume |

Targets read `.env` only through the shell (`set -a; source .env; set +a`); never print it.

## Conventions

- Trunk-based: `main` is the only long-lived branch; `dev`, `staging` and `prod` are bundle targets and GitHub environments, never branches. Use a short-lived branch per change and merge through a pull request with CI green.
- Conventional Commits: `type(scope): summary`, imperative and lower case. Types: `feat`, `fix`, `docs`, `test`, `refactor`, `build`, `ci`, `chore`. Scopes: a module (`config`, `quality`, `validate`, `context`, `runtime`, `generate`, `tasks`, `lakehouse`) or an area (`sql`, `infra`, `scripts`, `bundle`, `ci`); omit it when a change spans areas.
- Commits are authored by the maintainer; don't add tool attribution trailers (Co-Authored-By and the like) to commits or pull requests.
- Docs change in the same commit as the behavior they describe. Record decisions about stack, schemas, naming, identities, dependencies or check limits in `docs/DECISIONS.md` (date, decision, reason).
- Keep this file current when layout, commands or conventions change.
