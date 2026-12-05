# Platform v3: a generic lakehouse platform with a sample domain, rebuilt from scratch

Status: draft for Vitor's approval (2026-12-05). It replaces, for v3, `2026-12-04-generic-platform-design.md` and `2026-12-04-governance-v2-design.md`. Their decisions stand where this document doesn't change them; everything about migrating the running v2 is dropped, because v3 is rebuilt from scratch.

## Intent

The repos are a portfolio: a generic Databricks platform, plus one **sample** domain that shows it working. What matters:
1. **Governance that a company can run from the UI:** people, groups and their access are managed by admins in the Databricks UI, following one clear page of instructions.
2. **A clear CI/CD flow:** engineers change the domain repo; the platform's deploy rule checks and ships it; engineers can't change that rule.
3. **Nothing over-built:** every moving part must earn its place.

Breaking the running v2 is fine. Everything is destroyed and rebuilt from scratch, which also proves the onboarding path.

## Decisions (Vitor, 2026-12-04 and 2026-12-05)

| # | Decision |
|---|---|
| V1 | **The layout is layer catalogs:** `<env>_bronze`, `<env>_silver`, `<env>_gold` and `<env>_ops`. Schemas: `bronze.<source job>`, with that source's `landing` volume inside; `silver.<domain>`; `gold.<domain>` for the conformed dimensions; `gold.<mart job>` for each mart; `ops.<domain>` for bookkeeping (runs, watermarks, quarantine, quality results, the context graph and the stream checkpoints volume). That makes 12 catalogs; the quota is 50, 4 used (measured 2026-12-05). The environment stays in the catalog name, because a metastore is shared by every workspace of a region. |
| V2 | **Sample names:** domain `sample_retail`, project `sample_stockout`. Derived names: `sp_sample_stockout_{staging,prod,app}`, `sample_stockout_pipeline`, `sample_stockout_context`, scopes `sample_retail_<env>`, groups `sample_retail_{engineers,analysts,viewers}`. |
| V3 | **The platform-level name is `lakehouse-platform`:** AWS resources `lakehouse-platform-*`. |
| V4 | **Code holds infrastructure, service principals and their grants.** The UI holds users, groups, membership and people's data grants, recorded in `system.access.audit`. Warehouse and job permission lists are code, groups included, because the provider can only write whole lists there (governance-v2 D1, D13). |
| V5 | **The domain repo holds data, jobs and its bundle;** the platform holds everything else. Schemas and volumes are bundle resources with **no `grants`** (measured: bundle grants are authoritative, while a schema with no `grants` key leaves UI grants alone). |
| V6 | **The platform runs every deploy.** The jobs repo holds no Databricks secret; it dispatches the platform's `domain-deploy` and `domain-release` (federation isn't available on Free Edition). Before credentials exist, a job with no environment checks the jobs repo's files against an allow-list. |
| V7 | **A robot's rights:** `USE_CATALOG` + `CREATE_SCHEMA` on its environment's four catalogs; it owns the schemas it creates; no `MANAGE`. An owner can still grant on what it owns: detected through the audit log, not prevented. |
| V8 | **The context MCP runs locally,** as the user, over stdio. No Databricks App, no restart job, no call log. |
| V12 | **For Sunday, the sample domain declares no consumer app.** The Next.js app stays in the platform repo, unchanged, until it moves to the jobs repo on the new names after Sunday. Its principal and grants come with it. |
| V9 | **No staging mirror:** staging ingests from the real sources with the same code as prod. |
| V10 | **Promotion:** merge → staging deploy plus a full run that must end `SUCCESS`, tagged with its commit. A tag deploys that exact commit to prod after Vitor's approval, and the prod deploy runs nothing. |
| V11 | **The persona templates** (admin, engineer, analyst, viewer) are documented and applied in the UI, including Grok's UI-validated steps from 2026-12-05. |

## The job contract (what Grok builds the ETL on)

A job folder `jobs/<name>/` has `settings.yml` with `kind: source | conformed | mart`, plus today's keys. The generator passes each job the namespaces it may use, as job parameters that notebooks read as widgets (SQL files as `:named` parameters or `${...}`, whichever the generator already uses):

| Parameter | Value | Who gets it |
|---|---|---|
| `bronze` | `<env>_bronze.<job>` | `source` jobs |
| `silver` | `<env>_silver.<domain>` | every job |
| `conformed` | `<env>_gold.<domain>` | `conformed` and `mart` jobs |
| `gold` | `<env>_gold.<job>` | `mart` jobs |
| `ops` | `<env>_ops.<domain>` | every job |
| `landing` | `/Volumes/<env>_bronze/<job>/landing` | `source` jobs |

Every table a step reads or writes is named through a namespace parameter: `f"{silver}.items"` in a notebook, `IDENTIFIER(:silver || '.items')` in SQL. A bare `layer.table` (for example `FROM silver.stores` after a `USE`) is refused, because under layer catalogs it would resolve inside the wrong catalog. No step may contain a literal catalog name. `lakehouse-validate` enforces all three rules. Dev schemas and volumes come from a generated `resources/dev_house.sql` (`CREATE … IF NOT EXISTS`), which an engineer runs once in the SQL editor. `run_after` entries are `<layer>.<table>` (for example `silver.sales_daily`, `conformed.dim_store`).

## What else Grok found (2026-12-05), and where it lands

| Finding | v3 answer |
|---|---|
| Analysts can't run anything without the warehouse | `warehouse_groups` in `platform.yml` gives `analysts: CAN_USE` in code |
| Engineers have `CAN_MANAGE` on the warehouse | `engineers: CAN_USE` |
| The staging robot has `CAN_MANAGE` (for the App) | `CAN_USE`; there's no App |
| The app and context-App principals are missing from the authoritative lists | The lists are generated from `platform.yml` for every principal that exists, and the App is gone |
| Engineers can upload to staging and prod landing volumes | The persona matrix: engineers `WRITE_VOLUME` on `dev_bronze` only; staging and prod landing are written by the robots |
| `/Workspace/Shared` is writable by everyone, and holds an old `.bundle` | RUNBOOK cleanup; GOVERNANCE step: Shared stays readable by all and writable by admins only. Deploys use each robot's own folder |
| No persona matrix with entitlements and UI steps | GOVERNANCE: the matrix, with entitlements, warehouse access, Grok's UI steps and the test users |
| Admin is in the engineers group | GOVERNANCE: admins bypass the model; persona tests use the test users |
| A drift exercise | RUNBOOK: refresh-only plan, normal plan, import vs revert, with captured output |
| The README and DESIGN are stale | Rewritten around the platform and the sample domain, with interview notes |

## Non-goals

- Migrating v2. It's destroyed after v3 is green.
- A staging mirror, workload identity federation, SCIM, multiple workspaces (code only, in `infra/databricks/account`).
- Writing the ETL: Grok does that on the job contract above, including the SCD Type 2 dimension and the window-function mart.

## Acceptance

- **In the same workspace, creating only new objects** (v2 keeps running until it's torn down), the RUNBOOK's "Build from scratch" steps give:
  - the 12 catalogs;
  - the identities, the warehouse and the scopes;
  - a domain registered in GitHub.
- **A jobs repo merge** deploys staging and ends `SUCCESS`; a tag deploys prod and runs nothing.
- **The persona tests** (test engineer and test analyst) behave as the GOVERNANCE matrix says.
- **A UI grant on a schema** survives a deploy.
- **The acceptance grep** over the platform finds no sample name outside docs and fixtures.
