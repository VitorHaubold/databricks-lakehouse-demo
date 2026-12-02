# Governance

Who can change what in each environment, what enforces it, and how to check it yourself. Three catalogs share one Databricks workspace (Free Edition has one), so the line between environments is drawn by Unity Catalog grants, service principal identities and CI, all defined in this repo.

## The rule in one picture

```mermaid
flowchart LR
  eng["Engineers<br/>supply_chain_engineers"]
  subgraph gh["GitHub"]
    pr["Jobs repo pull request<br/>CI checks"] -->|if green| main["Merge to main"] -->|"staging passed, you tag it"| disp["Tag v*<br/>prod environment"]
  end
  subgraph ws["Databricks workspace"]
    dev[("dev_supply_chain<br/>sandbox")]
    stg[("staging_supply_chain<br/>prod-like gate")]
    prd[("prod_supply_chain<br/>locked")]
  end
  eng -->|own bundle copy of the jobs repo, edits in the UI| dev
  eng -->|open PR| pr
  main -->|"CI as sp_stockout_radar_staging: deploy + full run"| stg
  disp -->|"CI as sp_stockout_radar_prod: deploy"| prd
  ana["Analysts<br/>supply_chain_analysts"] -->|SELECT datamarts, conformed| prd
  app["Stockout Radar app<br/>sp_stockout_radar_app"] -->|"SELECT stockout_risk, ops; run the pipeline"| prd
```

People change dev directly. Staging and prod change only through a merged pull request, deployed by CI as each environment's service principal. Hand edits belong in dev: staging is only a useful test while it matches what prod will run.

## Identities

| Identity | Kind | Used by | Can write |
|---|---|---|---|
| `supply_chain_engineers` | Account group | Engineers | dev |
| `supply_chain_analysts` | Account group | Analysts | nothing |
| `sp_stockout_radar_staging` | Service principal | CI staging deploy, `run_as` of the staging job | staging |
| `sp_stockout_radar_prod` | Service principal | CI prod deploy, `run_as` of the prod job; owns prod objects | prod |
| `sp_stockout_radar_app` | Service principal | The Next.js app (OAuth M2M) | nothing; may run the prod job |
| `mcp-stockout-context` (service principal created with the App) | Service principal | The context App in staging | `ops.context_calls` (and, through the schema grant, any table of `ops`) |

Grants go to groups and service principals, never to individual users ([NAMING.md](NAMING.md)). Service principal secrets are created by `scripts/sp_secrets.py`, never by Terraform, so they never reach Terraform state.

## Data permissions

Defined in [infra/databricks/platform/catalogs.tf](../infra/databricks/platform/catalogs.tf) (catalog level) and [infra/databricks/project/grants.tf](../infra/databricks/project/grants.tf) (schema level, one state per environment).

| Who | dev_supply_chain | staging_supply_chain | prod_supply_chain |
|---|---|---|---|
| Engineers | `ALL_PRIVILEGES` | read; read/write the landing volumes | read; read/write the landing volumes |
| Analysts | none | none | `SELECT` on each datamart and `conformed` |
| App | none | none | `SELECT` on `stockout_risk` and `ops` (views run with their owner's rights, so not on `conformed`) |
| Staging SP | none | create, modify and read every project schema | none |
| Prod SP | none | none | create, modify and read every project schema |
| Context App's SP | none | `USE_CATALOG`; `SELECT` on `bronze`, `silver`, `conformed`, `gold`, `stockout_risk` and `ops`; `MODIFY` on `ops` | none |

Both resources are `databricks_grants`, which is **authoritative**: Terraform owns the complete list. A grant added by hand in the UI appears as drift in the next `make tf-plan-project ENV=prod` and is removed by the next apply ([RUNBOOK.md](RUNBOOK.md), "Terraform drift demo").

## The context App

The MCP server `stockout-context` runs in staging only, as the Databricks App `mcp-stockout-context` ([context_app.tf](../infra/databricks/project/context_app.tf), applied by the staging deploy; DECISIONS #90). The jobs repo's `deploy.yml` deploys its code after the bundle, as the staging service principal, from that principal's own workspace folder.

| Question | Answer |
|---|---|
| Who can use it | The group `supply_chain_engineers` (`CAN_USE`), and workspace admins. The service principal that applies the stack keeps `CAN_MANAGE`. Every call comes through the Databricks Apps proxy, which signs the caller in; the laptop bridge (`stockout-context --bridge <url>`) sends the engineer's CLI token |
| What it can read | It queries as its own service principal, not as the caller, because the forwarded user token is refused for a bearer caller. So any engineer using it sees what that principal reads: `USE_CATALOG` on `staging_supply_chain`, `SELECT` on `bronze`, `silver`, `conformed`, `gold`, `stockout_risk` and `ops`. Engineers already read all of staging, so it shows them nothing new, but it does not narrow them either, and a future narrower group would see the same as an engineer here |
| What it can write | `MODIFY` on the `ops` schema, because a grant on the single table `ops.context_calls` needs that table to exist when Terraform applies, and the pipeline creates it afterwards. Its code only inserts into `ops.context_calls` |
| What the call log records | One row per tool call in `staging_supply_chain.ops.context_calls`: when, the caller's email (the proxy header `x-forwarded-email`), the tool name, for `validate` the ids of the rules that failed, and whether the call ended in an error. Never the arguments (the files an agent sends) or the answer. A failed write logs a warning and never fails the call |
| How admins read it | `SELECT tool, count(*) FROM staging_supply_chain.ops.context_calls GROUP BY tool`, and `explode(split(rule_ids, ','))` for the rules agents break most |
| What the log cannot prove | Which rules an agent read or obeyed: context lives on the client (design, non-goals). It shows who asked the platform what |
| What stops it | A Free Edition App stops 24 hours after each start. The job `stockout_radar_context_app_restart` (Terraform, 04:00 UTC) restarts it, as the service principal that applied the stack |

Two grants of this App are in stacks CI does not apply: the platform stack's authoritative catalog grants and warehouse permissions do not list the App's service principal, so its next apply would remove them (comments in [catalogs.tf](../infra/databricks/platform/catalogs.tf) and [warehouse.tf](../infra/databricks/platform/warehouse.tf)).

## Secrets

Source API keys live in one Databricks secret scope per environment, defined in [infra/databricks/platform/secrets.tf](../infra/databricks/platform/secrets.tf):

| Scope | Who can read | Who can write |
|---|---|---|
| `supply_chain_dev` | Engineers (dev jobs run as the engineer) | Engineers (`WRITE`), for the sources they own |
| `supply_chain_staging` | `sp_stockout_radar_staging` | Workspace admins |
| `supply_chain_prod` | `sp_stockout_radar_prod` | Workspace admins |

Terraform creates the scopes and who may use them, never a value, so no key reaches Terraform state or a laptop's `.env`. The owner of a source puts its key in from a scratch notebook with the Databricks SDK (`dbutils.secrets` can only read, and the UI can't add values): the engineer in dev, a workspace admin in staging and prod, so engineers never hold production credentials ([RUNBOOK.md](RUNBOOK.md), "Set or rotate a source API key"). A job reads a key at run time with `dbutils.secrets.get`; Databricks redacts the literal value in notebook and job output (not a transformed one), and the CLI and API return values unredacted to whoever may read the scope. Never put a key in code, a committed notebook, a job parameter or a log line.

## Jobs and the code they run

Defined in the [jobs repo](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs): its `databricks.yml`, `resources/stockout_radar_pipeline.job.yml` and the `jobs/<name>/` folders (their job files are generated into `resources/jobs/`). This repo holds the platform they run on: the wheel and the reusable workflows.

There are five jobs: `m5`, `open_meteo`, `conformed_dimensions`, `stockout_risk` and the orchestrator `stockout_radar_pipeline`, which runs the other four in order and then `dq_checks`. Every job of an environment runs as that environment's identity, so a child job has the same rights as the orchestrator that starts it. The app may run the orchestrator only: it has `CAN_MANAGE_RUN` on `stockout_radar_pipeline`.

| | dev | staging | prod |
|---|---|---|---|
| Bundle mode | `development`: one prefixed copy per engineer | `production` | `production` |
| Runs as | the engineer | `sp_stockout_radar_staging` | `sp_stockout_radar_prod` |
| Deployed to | `/Workspace/Users/<engineer>/.bundle/…` | `/Workspace/Users/<staging SP>/.bundle/…` | `/Workspace/Users/<prod SP>/.bundle/…` |
| Engineers on the job | `CAN_MANAGE` | `CAN_VIEW` | `CAN_VIEW` |
| Others | none | none | app: `CAN_MANAGE_RUN` on the orchestrator |

The jobs read their SQL files and notebooks from the deployment folder at run time, and install the wheel from there. So whoever can write that folder controls what the jobs run, with their identity. That is why staging and prod deploy into each service principal's own folder, which only that principal and workspace admins can open. The bundle uploads only the `.sql` files and notebooks under `jobs/` of the jobs repo; the Python goes in the wheel.

## What `dq_checks` enforces

The last task of every run fails the run, with one error that lists every problem, when:
- a quality rule of the run failed (stale gold or a wrong risk row count fails the mart job's own `gold_checks` step);
- a table differs from the schema the code declares (the `CREATE` statements, silver and ops specs and bronze schemas): a missing table, a missing or unexpected column, or a different type, as `schema drift <schema>.<table>: ...`. Tables the code does not declare are ignored; views are checked only through the contract;
- a table or view the app reads lacks a column or type listed in the jobs repo's `jobs/stockout_risk/contract.json`, as `contract <schema>.<table>: ...`.

It runs in every environment, so a hand-made change to a table in staging or prod fails the next run. See [RUNBOOK.md](RUNBOOK.md), "Change a table's columns".

## Promotion

The promotion runs in the jobs repo: its `deploy.yml` and `release.yml` call this repo's reusable [jobs-deploy.yml](../.github/workflows/jobs-deploy.yml) and [jobs-release.yml](../.github/workflows/jobs-release.yml) at a pinned `platform-v*` release, and the `staging` and `prod` environments, their secrets and the prod reviewer belong to the jobs repo.

1. **Staging, automatic.** A merge to the jobs repo's `main` runs its `deploy.yml`. It plans the staging project stack (`infra/databricks/project`: schemas, volumes, grants), runs `scripts/plan_guard.py` on the plan, applies exactly that plan, validates the bundle, deploys it and runs the whole job. A plan the guard refuses stops the run before anything changes. It passes only when the run ends `SUCCESS`; `bundle run` alone also accepts `SUCCESS_WITH_FAILURES`, where a task failed but the last checks passed. Nothing reaches prod.
2. **Prod, by decision.** Pushing a `v*` tag in the jobs repo runs its `release.yml`. It deploys the tagged commit only if that commit is on `main` and has a successful `deploy.yml` run, so prod gets exactly the code staging validated, without running staging again. In the `prod` environment job it then does the same infrastructure steps as staging (plan, plan guard, apply of the prod project stack, bundle validate) before the deploy. The job goes through the `prod` GitHub environment: its secrets, and once the repository is public a required reviewer.
3. **Rollback** is a manual run of the jobs repo's `release.yml` with an older tag.
4. CI reaches AWS through GitHub OIDC (no stored keys) and Databricks with each environment's service principal, stored as that GitHub environment's secrets.
5. **Pull requests get no environment and no secrets.** `ci.yml` (here) and the jobs repo's `ci` run only checks that need none (lint, tests, `terraform validate`, gitleaks, the frontend). The AWS role trusts only jobs in the `staging` and `prod` environments, never `pull_request`, and each environment accepts only its branch (`main`) or tags (`v*`), so a pull request can't read state or change infrastructure.
6. **What CI applies and what it doesn't.** CI applies only `infra/databricks/project`, as the environment's service principal, which holds `CREATE_SCHEMA` and `MANAGE` on its own catalog only ([catalogs.tf](../infra/databricks/platform/catalogs.tf)) and write access to its own state file. The `aws/*`, `platform` and `account` stacks and the dev project stack stay with Vitor ([RUNBOOK.md](RUNBOOK.md), "Infrastructure changes are applied by CI").

Who may push `v*` tags is the real release permission, so a tag ruleset limits it to repository admins ([Going public](#going-public-done-2026-11-30)).

### The platform release and the reusable workflows

This repo no longer deploys the jobs (DECISIONS #89). The platform's own release is separate from the jobs' releases. Pushing a `platform-v*` tag runs [platform-release.yml](../.github/workflows/platform-release.yml): it fails unless the tag is `platform-v` plus the `pyproject.toml` version, runs `make check`, builds the wheel and publishes it as a GitHub release asset with `GITHUB_TOKEN` (no new secret). The wheel holds `lakehouse` only. A jobs repo pins one such version and calls the reusable workflows [jobs-ci.yml](../.github/workflows/jobs-ci.yml), [jobs-deploy.yml](../.github/workflows/jobs-deploy.yml) and [jobs-release.yml](../.github/workflows/jobs-release.yml) at that tag with `secrets: inherit`. They hold the steps that this repo's own `deploy.yml` and `release.yml` held before the jobs moved out (validate, generate, tests; plan guard, apply of the project stack, bundle deploy and run), run from the jobs repo's checkout. The environments, their secrets and the prod reviewer stay in the jobs repo, so the gates above apply unchanged; the AWS role trusts that repo's `staging` and `prod` environments through `github_extra_oidc_subject_prefixes`, which only Vitor applies.

## Review

[.github/CODEOWNERS](../.github/CODEOWNERS) names who reviews each area. GitHub uses the last matching line:

| Area | Paths | Team in a company |
|---|---|---|
| Platform (also the default) | `infra/`, `.github/`, `lakehouse/`, `scripts/`, `pyproject.toml`, `uv.lock`, `Makefile` | Platform |
| Each job (including each source system), and the conformed dimensions | In the [jobs repo](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs), whose CODEOWNERS has one line for all of `jobs/`; `jobs/conformed_dimensions/` needs every mart's agreement | The engineers who own that integration; data modeling for the dimensions |
| The app | `frontend/` | The app's developers |

A pull request requests a review from the owners of every file it touches, never from its author. Today every line names Vitor, the only person on the project, and GitHub doesn't let authors approve their own pull requests, so a review is **not required** ([DECISIONS #63](DECISIONS.md)). With a team, the owners become GitHub teams and the `main` ruleset requires a code owner's approval ([Going public](#going-public-done-2026-11-30)).

`tests/test_codeowners.py` fails when a platform path loses its line or a line names `jobs/`, `databricks.yml` or `resources/` again; in the jobs repo, the `jobs/` line means a new job can't land without an owner.

## Check it yourself

| Question | Command |
|---|---|
| Who has what on a catalog or schema? | `SHOW GRANTS ON CATALOG prod_supply_chain;` and `SHOW GRANTS ON SCHEMA prod_supply_chain.stockout_risk;` in the SQL editor |
| Has anyone changed grants by hand? | `make tf-plan-project ENV=prod` (should say No changes); the last `deploy` and `release` run summaries of the jobs repo show the plan too |
| Who can act as a service principal? | The rule set call under Known limits (read-only) |
| Who can change what the prod job runs? | `databricks jobs get <job id>` shows each task's file path (run it for each of the five jobs); `databricks permissions get directories <object id of that folder>` lists who can write it |
| Who can edit or run the prod job? | `databricks permissions get jobs <job id of stockout_radar_pipeline>` |
| Did the last prod run succeed fully? | `databricks jobs list-runs --job-id <orchestrator job id> --limit 1` and check `result_state` is `SUCCESS` |

## Found and fixed

| Date | Finding | Evidence | Fix |
|---|---|---|---|
| 2026-11-29 | Any workspace user could change what the prod job runs. | Staging and prod deployed to `/Workspace/Shared/.bundle/…`. `databricks permissions get directories` showed `users: CAN_MANAGE (inherited)` on the prod folder and on each SQL file; the prod job's SQL tasks read those files (`source: WORKSPACE`). Inherited folder permissions can't be narrowed, so the bundle's `CAN_VIEW` for engineers couldn't help. | Deploy into the `run_as` service principal's folder ([DECISIONS #57](DECISIONS.md)). |
| 2026-11-29 | The staging gate promoted a run in which a task had failed. | A staging run ended `SUCCESS_WITH_FAILURES` (`gold_comments` failed); `bundle run` exited 0 and the workflow was green. | The deploy step requires the run's `result_state` to be `SUCCESS`. |

## Known limits

- **Workspace admins bypass all of this.** Vitor is a workspace admin and owns the three catalogs (created with SQL, [DECISIONS #46](DECISIONS.md)). In a company, catalog ownership would belong to a platform group and admin rights would be kept for emergencies.
- **One workspace.** Free Edition has no account console, so the three catalogs can't be bound to separate workspaces. [infra/databricks/account](../infra/databricks/account) holds that setup as code: one workspace per environment, the prod catalog bound read-only into dev, and a cluster policy. CI validates it; nobody applies it.
- **MANAGE on the catalog is a broad right.** To update schemas and grants that Vitor created, each environment's SP holds `MANAGE` on its own catalog, which also lets it change grants there. It is limited to that catalog and exercised only by the guarded project plan. `MANAGE` is a documented catalog privilege but was not confirmed on this metastore: the first `make tf-platform` apply proves it (an error naming the privilege means the SPs need ownership of the schemas instead).
- **The SP sees every grant of its catalog.** With `MANAGE`, CI's plan (run as the SP) sees the same grants an admin's plan does, so the earlier difference for the landing schema's engineer grant should disappear.
- **"Nobody else can act as a service principal" is checked, not enforced.** Who may use a service principal is set by its account rule set, and Free Edition's account access-control API answers read-only checks, but Terraform doesn't manage it here. On 2026-11-30 `sp_stockout_radar_staging` had exactly one `servicePrincipal.manager` grant. Check it with the SDK, read-only: `w.account_access_control_proxy.get_rule_set(name=f"accounts/{account_id}/servicePrincipals/{application_id}/ruleSets/default", etag="")` and look for any principal besides the expected manager.
- **Analysts have no sandbox and no row filter.** The per-state row filter was cut ([DESIGN.md](DESIGN.md), cut order).
- **No group sync from an identity provider.** The groups were created in the workspace UI ([DECISIONS #47](DECISIONS.md)). In a company they would be synced from the identity provider to both Databricks and GitHub teams.

## Going public (done 2026-11-30)

The repository became public on 2026-11-30, with:

1. **Secret scanning and push protection** on.
2. **`main` ruleset:** pull request required, the 5 CI checks, linear history, no force pushes and no deletion. With a second person: also one approving review from a code owner.
3. **Tag ruleset** on `refs/tags/v*`: only the repository admin role (`actor_id: 5`) may create, update or delete release tags.
4. **`prod` environment:** a required reviewer (Vitor), and deployment rules allowing only tag `v*` and branch `main`.
5. **Actions:** workflows from outside contributors need approval.

Before the switch, the full git history, every pull request description and comment, and the latest Actions logs were scanned for keys, account IDs, workspace URLs and emails. gitleaks found nothing, and so did the targeted searches. The history keeps Databricks run IDs, which aren't secrets; the current docs don't quote them.
