# Platform design

The platform has no domain. Two settings, `domain` and `project`, come from a jobs repo's `platform.yml` and drive every name. The sample domain, `sample_retail` (project `sample_stockout`), lives in [databricks-lakehouse-demo-jobs](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs). Code in this repo never names it. When a decision here changes, update this file and [DECISIONS.md](DECISIONS.md) in the same commit.

## 1. Purpose

A Databricks lakehouse platform built, governed and promoted as code. A data engineer adds a job by writing PySpark and SQL; everything else is generated or enforced.

What it aims to show:
1. **Governance a company can run from the UI.** Admins manage people, groups and data grants in the Databricks UI, following one page ([GOVERNANCE.md](GOVERNANCE.md)).
2. **A clear CI/CD flow.** Engineers change the jobs repo. The platform's deploy rule checks and ships it, and engineers can't change that rule.
3. **Nothing over-built.** Every moving part earns its place.

Non-goals:
- Account-level Terraform applies, workload identity federation, SCIM and several workspaces: Free Edition has no account console. `infra/databricks/account` holds the multi-workspace setup as code, validated and never applied.
- Streaming and real-time serving. The platform is batch.
- Any data model, source or consumer. They belong to a jobs repo.

Failures even if it works: recurring AWS cost above a few cents a month, secrets or account ids in git history, numbers in docs that were not measured here, and simulated data that is not labeled as simulated.

## 2. Constraints

Databricks Free Edition ([LIMITATIONS_LOG.md](LIMITATIONS_LOG.md)):
- serverless compute only; one SQL warehouse; at most 5 concurrent job tasks; a daily fair-use quota;
- one workspace and one metastore; no account console or account APIs; no cluster policies;
- outbound internet limited to trusted domains.

AWS: S3 for Terraform state, AWS Budgets and SNS. Nothing is billed by the hour. Every resource is named `lakehouse-platform-*` and tagged `Project=lakehouse-platform`, `ManagedBy=terraform`.

Secrets live only in `.env` (gitignored), CLI profiles, GitHub secrets or Databricks secret scopes. Terraform never creates a secret value.

## 3. Layout

Four layer catalogs per environment, 12 in total (the quota is 50; 4 were in use before, measured 2026-12-05):

```
sources ─► <env>_bronze.<source job>   (landing volume, tables as landed)
              ▼  typing, dedupe, MERGE, quality rules → quarantine
          <env>_silver.<domain>
              ▼  SQL on the warehouse
          <env>_gold.<domain>          (conformed dimensions)
          <env>_gold.<mart job>        (facts and vw_* views, the consumer contract)
              ▼
          consumers: analysts, apps
          <env>_ops.<domain>           (runs, watermarks, quarantine, quality, context graph)
```

Why layer catalogs:
- Grants follow the layers' different audiences. Engineers read bronze, analysts read gold. One grant on a catalog says it.
- A new domain adds schemas, not catalogs, so the catalog count doesn't grow with domains.
- A source job owns its bronze schema and a mart job owns its gold schema, so a job can't reach another job's bronze or gold by accident.

The environment stays in the catalog name because a metastore is shared by every workspace of a region. In a company each environment would also get its own workspace with catalog bindings (`infra/databricks/account`, not applied). All patterns and examples: [NAMING.md](NAMING.md).

## 4. The job contract

A job folder `jobs/<name>/` has numbered steps (`.ipynb` or `.sql`) and a `settings.yml` with `kind: source | conformed | mart`. The generator passes each job the namespaces its kind may use, as job parameters (`bronze`, `silver`, `conformed`, `gold`, `ops`, `landing`). The table of parameters per kind is in [ADDING_A_JOB.md](ADDING_A_JOB.md).

Rules, checked by `lakehouse-validate`:
- Every table is named through a namespace parameter: `f"{silver}.items"` in a notebook, `IDENTIFIER(:silver || '.items')` in SQL.
- A bare `layer.table` and a literal catalog name are refused: under layer catalogs they would resolve in the wrong catalog.
- `run_after` entries are table ids: `silver.sales_daily`, `conformed.dim_store`, `ops.t`, `bronze.<job>.t`, `gold.<job>.t`.
- Exactly one job creates each table.

Why it is a contract: jobs can't hard-code where they run, so the same folder runs in dev, staging and prod, and the graph knows every table's owner.

## 5. Governance model

Three layers ([GOVERNANCE.md](GOVERNANCE.md) has the matrix, the UI steps and the audit queries):

| Layer | Holds |
|---|---|
| Code (Terraform, bundles) | Infrastructure, robots (`sp_<project>_{staging,prod,app}`) and their grants, secret scopes, the warehouse and job permission lists |
| Deploy rule (platform workflows) | What a jobs repo may ship and when |
| UI | Users, groups, membership and people's data grants, recorded in `system.access.audit` |

`app` is an optional `platform.yml` key for a domain with a separate consumer app; the sample domain has none.

- Four personas: admin, engineer, analyst, viewer. Engineers get all privileges in dev and read in staging and prod. Analysts read `prod_gold`. Viewers read a mart's views.
- A robot has `USE_CATALOG` and `CREATE_SCHEMA` on its environment's four catalogs, owns what it creates and has no `MANAGE`. It can grant on what it owns; the audit log detects that.
- Schemas and volumes in the bundle carry no `grants`, so a deploy leaves UI grants alone.
- No group in Terraform, except the warehouse and job permission lists, which the provider can only write whole.

## 6. Infrastructure as code

| Stack | State | Manages | Applied by |
|---|---|---|---|
| `infra/aws/bootstrap` | local, gitignored | S3 state bucket `lakehouse-platform-tfstate-<account id>` (versioning, TLS only) | A platform admin, once |
| `infra/aws/main` | S3 `aws/main.tfstate` | US$1 budget and its SNS topic | A platform admin |
| `infra/databricks/shared` | S3 `databricks/shared.tfstate` | The 12 catalogs (created with SQL by `make catalogs`, then imported), the starter warehouse (imported) and its access list | A platform admin |
| `infra/databricks/domain` | S3 `databricks/domains/<domain>.tfstate` | One domain: robots, their `databricks_grant`s, secret scopes | A platform admin |
| `infra/databricks/account` | none | Metastore, per-environment workspaces, bindings | Never applied; `validate` in CI |

- S3 backend with `use_lockfile = true`; no DynamoDB.
- The Databricks stacks read `domain` and `project` from the jobs repo's `platform.yml`. No `.tf` file names a domain or project; a test greps for it.
- `scripts/plan_guard.py` reads `terraform show -json` and fails on resources outside the prefix, off-pattern names, groups outside the allowed lists, and deletes or replaces not explicitly allowed. It runs before every apply.

## 7. The platform code

One wheel, `lakehouse-platform`, holds the package `lakehouse` (module map in [AGENTS.md](../AGENTS.md)): `config` (every catalog and namespace name), `quality`, `validate`, `runtime`, `generate`, `context` and `tasks`. The wheel never imports a job. A jobs repo pins a release in `platform.yml`, and serverless jobs install that release's wheel from its GitHub release URL.

## 8. Jobs and the pipeline

The jobs, the bundle and the generated job files live in the jobs repo.
- Targets `dev` (development mode), `staging` and `prod` (production mode, `run_as` the environment's robot).
- The generator writes one job per folder and an orchestrator `<project>_pipeline` that runs them in `run_after` order, then `dq_checks` (`run_if: ALL_DONE`). The orchestrator passes its run id, `as_of_date` and the commit to every child job.
- `max_concurrent_runs: 1`, retries on ingestion, timeouts on every task, failure email.
- Schedules run only in prod.

Data quality: rules are declared as data, failing rows go to `ops` quarantine, and `dq_checks` fails the run on a failed rule, schema drift or a broken consumer contract.

## 9. The context server

The MCP server `lakehouse-context` runs locally, as the user, over stdio. It serves the job rules, `validate`, `scaffold_job` and the graph (`lineage`, `job_info`, `describe_table`, `job_status`, `explain_failure`) to editors and coding assistants.
- The graph is built from the job folders and written to `ops.context_*` by the `context_graph` task of the staging deploy. The server reads it with the user's own grants and merges the working copy's `jobs/` folder over it.
- Without a login it still starts: rules, `validate` and `scaffold_job` work on files.

## 10. CI/CD

- `ci.yml` (this repo): ruff, pytest, local Spark tests, gitleaks, `terraform fmt` and `validate` for every stack, actionlint. Least `permissions`, actions pinned by SHA.
- `platform-release.yml`: a `platform-v*` tag publishes the wheel as a GitHub release.
- The jobs repo's `ci` calls `jobs-ci.yml` (validate, generate with no diff, the bundle allow-list; no secret).
- A merge in the jobs repo dispatches `domain-deploy.yml` here: job `checks` (no environment, no secret), then job `staging` in `<domain>-staging`: deploy as `sp_<project>_staging`, run the pipeline (must end `SUCCESS`), run the context job.
- A `v*` tag dispatches `domain-release.yml`: `checks`, `verify` (a `SUCCESS` staging run of that exact commit, started by the staging robot), then `deploy` in `<domain>-prod` after the reviewer approves. A prod deploy runs nothing.
- CI never applies Terraform.

## 11. Trade-offs

**Two repos (platform and jobs).**
- Why: engineers change data and jobs often; the rules and credentials change rarely and need review.
- Cost: a version pin to maintain (`platform.yml`) and two places to look.
- Failure mode: a jobs repo pins an old wheel and drifts from the rules. `jobs-ci` runs the pinned platform's checks, so drift shows in CI.

**The plan guard.**
- Why: Terraform will delete a catalog if the plan says so. The guard refuses deletes, replaces and off-pattern names unless a person allows them by flag.
- Cost: a flag for a legitimate replace.
- Failure mode: someone applies without the guard. The `make` targets chain it, and a person applies, so the habit is the control.

**State and drift.**
- Why: remote state with a lockfile, one state per stack and per domain, so a domain apply can't touch another.
- Cost: the shared stack must be planned after every domain stack, because it looks robots up by name.
- Failure mode: a hand edit in the UI to something code owns. The [drift exercise](RUNBOOK.md#drift-exercise) shows how to see it (`plan -refresh-only`) and decide: write it in code or let the apply revert it.

**The staging gate.**
- Why: prod gets exactly the commit a full staging run passed. `verify` checks the run's result, its starter and its commit parameter.
- Cost: staging ingests from the real sources (no mirror), so it uses real quota.
- Failure mode: a task fails but the run ends `SUCCESS_WITH_FAILURES`. The gate wants exactly `SUCCESS`.

**UI governance.**
- Why: a company's admins work in the UI, and the audit log records it.
- Cost: people's grants aren't in git, so a pull request can't show them.
- Failure mode: an admin over-grants. The audit queries find it, and the persona tests catch it.

**Honest limits.**
- Free Edition: one workspace, no account APIs, no federation, so a jobs repo needs a dispatch token ([LIMITATIONS_LOG.md](LIMITATIONS_LOG.md)).
- GitHub Actions is the only runner. Batch only: no streaming or low-latency serving.
- Admins bypass the model, and a robot can grant on what it owns (detected, not prevented).
