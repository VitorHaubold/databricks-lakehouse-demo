# Platform design

Status: platform v3 (2026-12-05; spec: `docs/superpowers/specs/2026-12-05-platform-v3-design.md`). When a decision here changes, update this file and add a line to `docs/DECISIONS.md` in the same commit.

The platform has no domain. Two settings, `domain` and `project`, come from the jobs repo's `platform.yml` and drive every name. The sample domain, `sample_retail` (project `sample_stockout`), lives in [databricks-lakehouse-demo-jobs](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs). Code in this repo never names it.

## 1. Purpose

A Databricks lakehouse platform built, governed and promoted as code, where a data engineer adds a job by writing PySpark and SQL, and coding agents learn the rules from a local server.

What a reviewer should see:
1. **Governance a company can run from the UI.** Admins manage people, groups and data grants in the Databricks UI, following one page ([GOVERNANCE.md](GOVERNANCE.md)).
2. **A clear CI/CD flow.** Engineers change the jobs repo. The platform's deploy rule checks and ships it. Engineers can't change that rule.
3. **Nothing over-built.** Every moving part earns its place.

### Non-goals

- Account-level Terraform applies, workload identity federation, SCIM, several workspaces: Free Edition has no account console. `infra/databricks/account` holds the multi-workspace setup as code, validated and never applied.
- Streaming and real-time serving. The platform is batch.
- Any data model, source or consumer: they belong to a jobs repo.

### Anti-goals (failure even if it works)

- Recurring AWS cost above a few cents a month, or any service billed by the hour.
- Secrets, account ids, workspace URLs or emails in git history.
- Code nobody on the project can explain; numbers in docs that were not measured here.
- Simulated data that is not labeled as simulated.

## 2. Constraints

Databricks Free Edition ([LIMITATIONS_LOG.md](LIMITATIONS_LOG.md)):
- serverless compute only; one SQL warehouse; at most 5 concurrent job tasks; a daily fair-use quota;
- one workspace and one metastore; no account console, no account APIs; no cluster policies;
- outbound internet limited to trusted domains; no commercial use.

AWS: S3 for Terraform state (SSE-S3), AWS Budgets and SNS. Nothing billed by the hour. Every resource is named `lakehouse-platform-*` and tagged `Project=lakehouse-platform`, `ManagedBy=terraform`.

Secrets live only in `.env` (gitignored), CLI profiles, GitHub secrets or the platforms themselves. Terraform never creates a secret. A source's API key goes into the scope `<domain>_<env>` from a scratch notebook.

## 3. The layout and why

Layer catalogs. Per environment, four catalogs:

| Catalog | Holds | Schemas |
|---|---|---|
| `<env>_bronze` | Raw data, as landed | `<source job>`, with that source's `landing` volume |
| `<env>_silver` | Cleaned, deduplicated data | `<domain>` |
| `<env>_gold` | Conformed dimensions and marts | `<domain>` (dimensions), `<mart job>` (one per mart) |
| `<env>_ops` | Bookkeeping: runs, watermarks, quarantine, quality results, the context graph | `<domain>`, and the `checkpoints` volume |

That is 12 catalogs for 3 environments. The quota is 50; 4 were in use before (measured 2026-12-05).

Why layer catalogs:
- Grants follow the layers' different audiences. Engineers read bronze, analysts read gold. One grant on a catalog says it.
- A new domain adds schemas, not catalogs, so the catalog count doesn't grow with domains.
- A source job owns its bronze schema. A mart job owns its gold schema. A job can't reach another job's bronze or gold by accident.

Why the environment stays in the catalog name: a metastore is shared by every workspace of a region. With separate workspaces per environment, `prod_gold` and `dev_gold` would still need different names. In a company, each environment would also get its own workspace with catalog bindings (`infra/databricks/account`, not applied).

Full rules: [NAMING.md](NAMING.md).

```
sources ─► <env>_bronze.<source job>   (landing volume, tables as landed)
              ▼  typing, dedupe, MERGE, quality rules → quarantine
          <env>_silver.<domain>
              ▼  SQL on the warehouse
          <env>_gold.<domain>          (conformed dimensions)
          <env>_gold.<mart job>        (facts and vw_* views, the consumer contract)
              ▼
          consumers: analysts, apps, agents
          <env>_ops.<domain>           (runs, watermarks, quarantine, quality, context graph)
```

## 4. The job contract

A job folder `jobs/<name>/` has numbered steps (`.ipynb` or `.sql`) and `settings.yml` with `kind: source | conformed | mart`. The generator passes each job the namespaces it may use, as job parameters:

| Parameter | Value | Given to |
|---|---|---|
| `bronze` | `<env>_bronze.<job>` | `source` jobs |
| `silver` | `<env>_silver.<domain>` | every job |
| `conformed` | `<env>_gold.<domain>` | `conformed` and `mart` jobs |
| `gold` | `<env>_gold.<job>` | `mart` jobs |
| `ops` | `<env>_ops.<domain>` | every job |
| `landing` | `/Volumes/<env>_bronze/<job>/landing` | `source` jobs |

Rules, checked by `lakehouse-validate`:
- Every table is named through a namespace parameter: `f"{silver}.items"` in a notebook, `IDENTIFIER(:silver || '.items')` in SQL.
- A bare `layer.table` is refused: under layer catalogs it would resolve in the wrong catalog.
- No step contains a literal catalog name.
- `run_after` entries are table ids: `silver.sales_daily`, `conformed.dim_store`, `ops.t`, `bronze.<job>.t`, `gold.<job>.t`.

Why it is a contract: the jobs can't hard-code where they run, so the same folder runs in dev, staging and prod, and the graph knows every table's owner. Dev schemas and volumes come from the generated `resources/dev_house.sql`, which an engineer runs once. How to write a job: [ADDING_A_JOB.md](ADDING_A_JOB.md).

## 5. Governance model

Three layers ([GOVERNANCE.md](GOVERNANCE.md) has the matrix, the UI steps and the audit queries):

| Layer | Holds |
|---|---|
| Code (Terraform, bundles) | Infrastructure, robots (`sp_<project>_{staging,prod,app}`) and their grants, scopes, the warehouse and job permission lists |
| Deploy rule (platform workflows) | What a jobs repo may ship and when |
| UI | Users, groups, membership, people's data grants; recorded in `system.access.audit` |

- Four personas: admin, engineer, analyst, viewer. Engineers get all privileges in dev and read in staging and prod. Analysts read `prod_gold`. Viewers read a mart's views.
- A robot has `USE_CATALOG` and `CREATE_SCHEMA` on its environment's four catalogs, owns what it creates and has no `MANAGE`. It can grant on what it owns; the audit log detects that.
- Schemas and volumes in the bundle carry no `grants`, so a deploy leaves UI grants alone.
- No group in Terraform, except the warehouse and job permission lists, which the provider can only write whole.

## 6. Infrastructure as code

| Stack | State | Manages | Applied by |
|---|---|---|---|
| `infra/aws/bootstrap` | local, gitignored | S3 state bucket `lakehouse-platform-tfstate-<account id>` (versioning, TLS only) | Vitor, once |
| `infra/aws/main` | S3 `aws/main.tfstate` | US$1 budget and its SNS topic | Vitor |
| `infra/databricks/shared` | S3 `databricks/shared.tfstate` | The 12 catalogs (created with SQL by `make catalogs`, then imported), the starter warehouse (imported) and its access list | Vitor |
| `infra/databricks/domain` | S3 `databricks/domains/<domain>.tfstate` | One domain: robots, their `databricks_grant`s, secret scopes | Vitor |
| `infra/databricks/account` | none | Metastore, per-environment workspaces, bindings | Never applied; `validate` in CI |

- S3 backend with `use_lockfile = true`; no DynamoDB.
- The Databricks stacks read `domain` and `project` from the jobs repo's `platform.yml` ([DECISIONS #97](DECISIONS.md)). No `.tf` file names a domain or project; a test greps for it.
- `scripts/plan_guard.py` reads `terraform show -json` and fails on resources outside the prefix, off-pattern names, groups outside the allowed lists, and deletes or replaces not explicitly allowed. It runs before every apply.

## 7. The platform code

One wheel, `lakehouse-platform`, holds the package `lakehouse` (module map in `AGENTS.md`): `config` (every catalog and namespace name), `quality`, `validate`, `runtime`, `generate`, `context`, `tasks`. The wheel never imports a job. A jobs repo pins a release in `platform.yml`, and serverless jobs install that release's wheel from its GitHub release URL.

## 8. Jobs and the pipeline

The jobs, the bundle and the generated job files live in the jobs repo.
- Targets `dev` (development mode), `staging` and `prod` (production mode, `run_as` the environment's robot).
- The generator writes one job per folder and an orchestrator `<project>_pipeline` that runs them in `run_after` order, then `dq_checks` (`run_if: ALL_DONE`). The orchestrator passes its run id, `as_of_date` and the commit to every child job.
- `max_concurrent_runs: 1`, retries on ingestion, timeouts on every task, failure email.
- Schedules run only in prod.

Data quality: rules declared as data; failing rows go to `ops` quarantine; `dq_checks` fails the run on a failed rule, schema drift or a broken consumer contract ([GOVERNANCE.md](GOVERNANCE.md)).

## 9. The agent context layer

The MCP server `lakehouse-context` runs **locally, as the user, over stdio** ([DECISIONS #96](DECISIONS.md)). It gives coding agents `get_rules`, `validate`, `scaffold_job`, and the graph: `lineage`, `job_info`, `describe_table`, `job_status`, `explain_failure`.
- The graph is built from the job folders and written to `ops.context_*` by the `context_graph` task of the staging deploy. The server reads it with the user's own grants and merges the working copy's `jobs/` folder over it.
- Without a login it still starts: rules, `validate` and `scaffold_job` work on files.
- MCP config files (`.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json`) are in both repos.

## 10. CI/CD

- `ci.yml` (this repo): ruff, pytest, local Spark tests, gitleaks, `terraform fmt` and `validate` for every stack, actionlint. Least `permissions`, actions pinned by SHA.
- `platform-release.yml`: a `platform-v*` tag publishes the wheel as a GitHub release.
- The jobs repo's `ci` calls `jobs-ci.yml` (validate, generate with no diff, the bundle allow-list; no secret).
- A merge in the jobs repo dispatches `domain-deploy.yml` here: job `checks` (no environment, no secret), then job `staging` in `<domain>-staging`: deploy as `sp_<project>_staging`, run the pipeline (must end `SUCCESS`), run the context job.
- A `v*` tag dispatches `domain-release.yml`: `checks`, `verify` (a `SUCCESS` staging run of that exact commit, started by the staging robot), then `deploy` in `<domain>-prod` after the reviewer approves. A prod deploy runs nothing.
- CI never applies Terraform ([DECISIONS #97, #98](DECISIONS.md)).

## 11. Make targets (the README's contract)

`setup`, `check`, `lint`, `imports`, `unused`, `test`, `test-spark`, `tf-check`, `tf-plan-bootstrap|aws|domain|shared`, `tf-bootstrap`, `tf-aws`, `tf-domain`, `tf-shared`, `catalogs`, `sp-secrets`, `replay`, `teardown`. Targets that apply, destroy or create secrets are for Vitor only ([AGENTS.md](../AGENTS.md)).

## 12. How I'd explain it

For each choice: why, the trade-off, and how it fails.

**Two repos (platform and jobs).**
- Why: engineers change data and jobs often; the rules and credentials change rarely and need review. Separate repos give separate owners and reviewers.
- Trade-off: a version pin to maintain (`platform.yml`) and two places to look.
- Failure mode: a jobs repo pins an old wheel and drifts from the rules. `jobs-ci` runs the pinned platform's checks, so drift shows in CI.

**The plan guard.**
- Why: Terraform will happily delete a catalog if the plan says so. The guard reads the plan and refuses deletes, replaces and off-pattern names unless a person allows them by flag.
- Trade-off: a sometimes-annoying flag for a legitimate replace.
- Failure mode: someone applies without the guard. The Make targets chain it, and a human applies, so the habit is the control.

**State and drift.**
- Why: remote S3 state with a lockfile, one state per stack and per domain, so a domain apply can't touch another.
- Trade-off: the shared stack must be planned after every domain stack, because it looks robots up by name.
- Failure mode: a hand edit in the UI to something code owns. The RUNBOOK drift exercise shows how to see it (`plan -refresh-only`) and decide: write it in code or let the apply revert it.

**Secrets.**
- Why: no secret in git, state or the jobs repo. Robot secrets come from a script that writes them straight into GitHub environments; source keys go into scopes from a notebook.
- Trade-off: rotation is manual every 90 days.
- Failure mode: a leaked key. gitleaks runs in pre-commit and CI, and scopes limit who can read.

**Bundles.**
- Why: jobs, schemas and volumes deploy together, so a schema exists when its job needs it.
- Trade-off: bundle grants and job permissions are authoritative (measured), so schemas carry no `grants` and job permission lists are complete.
- Failure mode: a deploy erasing a UI grant. Avoided by leaving `grants` out; the acceptance test is a UI grant surviving a deploy.

**The staging gate.**
- Why: prod gets exactly the commit a full staging run passed. `verify` checks the run's result, its starter and its commit parameter.
- Trade-off: staging ingests from the real sources (no mirror), so it uses real quota.
- Failure mode: a task that fails but lets the run end `SUCCESS_WITH_FAILURES`. The gate wants exactly `SUCCESS`.

**Layer catalogs.** See section 3. Failure mode: a bare table name resolving in the wrong catalog; `lakehouse-validate` refuses it.

**UI governance.**
- Why: a company's admins work in the UI, and the audit log records it.
- Trade-off: people's grants aren't in git, so a review can't see them.
- Failure mode: an admin over-grants. The audit queries find it; the persona tests catch it.

**The local MCP.**
- Why: it runs as the user, with their grants. No shared service principal, no App, no restart job.
- Trade-off: each engineer sets it up; nothing is logged centrally.
- Failure mode: a stale graph. It refreshes with each staging deploy; the working copy merges over it.

**Honest limits.**
- Free Edition: one workspace, no account APIs, no federation, so a jobs repo needs a dispatch token. See [LIMITATIONS_LOG.md](LIMITATIONS_LOG.md).
- GitHub Actions is the only runner; there's no other CI.
- Batch only: no streaming or low-latency serving.
- Admins bypass the model, and a robot can grant on what it owns (detected, not prevented).
