# Governance v2: who builds what

Status: draft for Vitor's approval (2026-12-04). Decisions taken with Vitor the same day; the discussion is summarised at https://claude.ai/artifact/9FDJV3cVpHwGegpExaBX7g. It ships in one release with the generic platform work (`2026-12-04-generic-platform-design.md`, branch `v3-generic-platform`, paused at `468e64e`).

## Intent

The project became two repos: a platform, and a jobs (ETL) repo for one domain. The ownership lines did not move with it:
- the Terraform that builds a domain's schemas and grants still lives in the platform repo;
- the jobs repo's CI holds the credentials that apply it;
- people's permissions are hard-coded in Terraform;
- anyone who can merge to the jobs repo's workflows could use the deploy credentials directly, and the prod release trusts the jobs repo's own record that staging passed.

The goal is one clear line, in Vitor's analogy:
- **Land and foundations (platform repo, applied by an admin):** cloud resources, workspaces, catalogs, compute, every identity, and the "building code" domains build with.
- **The house, plumbing and wiring (jobs repo, built by the platform's deploy rule):** the domain's ETL code (notebooks, SQL, jobs) and its infrastructure (schemas, marts, volumes, the grants for its own robots and app), all in the bundle.
- **Furniture (people, in the Databricks UI):** users, groups, membership and people's data grants, recorded in the audit log.

Data engineers change the house in the jobs repo, following the deployment rules the platform provides. They cannot change those rules.

## Goals

1. Code holds infrastructure, service principals and their grants. The UI holds users, groups, membership and every data grant to a person or group. A new user starts with no permissions until an admin assigns a role.
2. A domain's house (code and infrastructure) is declared in its jobs repo's bundle and built only by the platform's deploy rule, inside that domain's catalogs.
3. Engineers cannot change the deploy rule, use its credentials outside it, or skip the staging gate.
4. A deploy never runs anything in prod. Staging proves each commit with a full run on prod's real input files before it can be released.
5. No grant is revoked during the switch, and no catalog, schema, table, volume, principal or AWS resource is recreated.

## Non-goals

- Identity provider sync (SCIM): no IdP on Free Edition; the role templates are applied by hand.
- Write-audit-publish, backfill tooling and other prod data-protection mechanics inside the jobs: documented in DESIGN.md as practice, not built here.
- The three-workspace setup: stays code only in `infra/databricks/account`.
- A central log of agent calls (dropped with the App).
- The parked topics: commits only from a validated session; RAG over the docs.

## Anti-goals (a failure even if it works)

- A deploy that removes a data grant someone made in the UI.
- A jobs repo change that widens a robot's rights, grants a person access, or skips the staging gate.
- A domain's robot reaching another domain's catalog or the platform.
- Domain or project names back in the platform repo's code.
- An agent seeing, through the MCP, data its user cannot see.

## Constraints

- Free Edition: one workspace, serverless only, a daily compute quota, no account console, one SQL warehouse. Unity Catalog accepts only account groups, created in the UI (LIMITATIONS_LOG).
- `system.access.audit` is available. Probed 2026-12-04: `updatePermissions`, `createGroup`, `addPrincipalsToGroup` and `removePrincipalsFromGroup` are recorded.
- The Databricks Terraform provider (1.145) has `databricks_grant` (one principal, additive) and `databricks_grants` (whole list) for Unity Catalog, but only `databricks_permissions` (whole list) for warehouses, jobs and Apps. There is no additive per-principal permission on those objects.
- The context App cannot query as its caller for agent (bearer) callers: the forwarded user token is refused (DECISIONS #90, 2026-12-02).
- Agents run `fmt`, `validate` and `plan` only; Vitor applies. `AGENTS.md` rules hold.

## Decisions

| # | Topic | Decision | By |
|---|---|---|---|
| D1 | Code vs UI | Service principals, API clients and their grants are code. Users, groups, membership and people's data grants are UI, audited through `system.access.audit`. | Vitor |
| D2 | Layers | Platform: foundations and building code. Jobs repo: the house. UI: furniture. | Vitor |
| D3 | The house is the bundle | Schemas (base layers and marts), volumes and the grants to the domain's own robots and app are bundle resources in the jobs repo, next to the jobs. No Terraform in the jobs repo. | Vitor |
| D4 | App identity | A consumer app's service principal exists only when the domain declares it in `platform.yml`, with the marts it reads (explicit list, DECISIONS #72; the branch's #93 "every mart" is reverted). | Vitor |
| D5 | Engineers vs the deploy rule | Engineers cannot change the deploy rule, use its credentials, or skip the staging gate. | Vitor |
| D6 | Robot credentials | Bound to the platform's deploy workflows (`job_workflow_ref`). If Free Edition can't do that, the platform repo holds the secrets and runs the deploys. | Vitor |
| D7 | Robot rights | `USE_CATALOG` + `CREATE_SCHEMA` on its own catalog; it owns its schemas and volumes; no `MANAGE`. | Vitor |
| D8 | Grant switch | One apply, nothing revoked: Terraform forgets the whole-list grants (`removed`, `destroy = false`) and adds per-principal ones. Existing group grants stay and become UI-managed. | Vitor |
| D9 | Role templates | Four personas applied in the UI from a documented matrix. Analysts may schedule SQL queries and alerts. | Vitor |
| D10 | Agent context | Agents run `lakehouse-context` locally, signed in as themselves, so Unity Catalog enforces their own grants. The staging App, its identity and its restart job are retired; no call log. | Vitor |
| D11 | Staging data | A platform job mirrors prod's landing files into staging's; staging processes them with its own pipeline. | Vitor |
| D12 | Staging runs | A full staging run on every merge. A release needs that commit's staging run to have ended `SUCCESS`, checked by the platform in Databricks. | Vitor |
| D13 | Warehouse and job permissions | Code owns their full permission lists, groups included: a documented exception to D1, because the provider can only write whole lists there. | Vitor |
| D14 | Domain list | The platform stacks read each registered jobs repo's `platform.yml`; Vitor's `.env` lists their local paths (`JOBS_ROOTS`). | Vitor |
| D15 | Branching | One codebase, trunk plus `v*` tags; no environment folders or branches (DECISIONS #48 stands). | Claude, delegated |
| D16 | Prod runs | A prod deploy runs nothing; schedules and table triggers do. Backfills and destructive changes are explicit, reviewed operations. | Claude, delegated |

## Approaches considered

**How the house is declared.**
- *Bundle resources (chosen).* One tool and one file set for the whole house; engineers already write bundle YAML; `bundle validate -o json` gives the platform the resolved configuration to check before anything is deployed.
- *Platform-generated Terraform from `platform.yml`.* Keeps Terraform for schemas, but splits the house across two tools, and every new kind of object needs a platform change.
- *The jobs repo's own Terraform, instantiating a platform module.* Rejected: the deploy rule would run arbitrary Terraform from the jobs repo with the credentials (`data "external"`, provisioners, module sources, backends).

**Keeping engineers away from the credentials.**
- *Federation bound to the workflow file, plus a validated bundle (chosen, if available).* No secret in the jobs repo; the credentials only exist inside the platform's workflow, which deploys only a bundle it has checked.
- *Platform runs the deploys (fallback).* Secrets only in the platform repo; a jobs repo merge or tag triggers a platform workflow that checks out that commit.
- *Stored secrets plus review (rejected).* Only protects once there is a second reviewer.

**Agent context.**
- *Local server with the user's own login (chosen).* Exact per-user permissions with no App.
- *A shared App as its own identity (rejected).* Everyone would see every domain's data through it.

**Staging data.**
- *Mirror prod's landing files (chosen).* Real inputs, staging's own processing, no ownership or checkpoint problems.
- *Deep clone of prod tables (rejected).* Stream checkpoints live in volumes and aren't cloned; bronze matches source files by their full prod paths and would reload everything; cloned tables would be owned by the refresh identity.
- *Rebuild from sources (today).* Isolated, but staging's inputs can differ from prod's.

## Design

### Ownership

| Thing | Declared in | Applied by |
|---|---|---|
| AWS: state bucket, CI trust, budget | platform `infra/aws/*` | Vitor |
| Workspaces and catalog bindings | platform `infra/databricks/account` | nobody on Free Edition |
| Catalogs `<env>_<domain>` for each registered domain | platform `infra/databricks/platform` | Vitor |
| Service principals per domain: `sp_<project>_staging`, `_prod`, `_app` (only if declared), `_mirror` | platform stack | Vitor |
| The deed: each robot's `USE_CATALOG` + `CREATE_SCHEMA` on its own catalog; the declared app's `USE_CATALOG` on prod | platform stack | Vitor |
| Warehouse and its full permission list (robots, app, groups) | platform stack | Vitor |
| Secret scopes `<domain>_<env>` and robots' `READ` | platform stack | Vitor |
| The mirror job (prod landing → staging landing) and its grants | platform stack | Vitor |
| Building code: wheel, generator, validate rules, bundle checks, reusable workflows | platform repo | `platform-v*` release |
| ETL code: notebooks, SQL, job settings | jobs repo `jobs/` | platform deploy rule |
| Schemas (base layers and marts), volumes, grants to its robots and app | jobs repo bundle `resources/` | platform deploy rule |
| Jobs and their full permission lists | jobs repo bundle | platform deploy rule |
| Users, groups, membership, people's data grants and scope ACLs | — | admin, UI |

### The platform reads the registered domains

`JOBS_ROOTS` in Vitor's `.env` lists the jobs repo checkouts. The platform stacks read each one's `platform.yml`: `domain`, `project`, `marts`, and an optional `app: {marts: [...]}`. A missing key fails the plan naming the file and the key. The AWS stacks keep one `project` for their own names (they're the platform's, not a domain's): today's `stockout-radar-*` names stay, set in `.env`.

### The house in the bundle

- The generator (`lakehouse-generate`) writes, from `platform.yml` and the job folders, the bundle resources for the base schemas, one schema per mart, the landing volumes, and their grants to the environment's robot and (prod) the declared app. Engineers don't hand-write them; a change is a `platform.yml` or job-folder change, regenerated like today's `resources/`.
- **Probe B1:** do bundle schema and volume `grants` replace all grants on the object, or only add the listed ones? If they replace, the generator lists only robot and app grants, and the bundle can't be used for grants on objects people also grant on. Then the robot and app grants move to the platform stack as `databricks_grant` per principal on the domain's schemas (the platform knows the marts from `platform.yml`), and the bundle declares only the schemas and volumes.
- **Probe B2:** existing schemas and volumes are adopted by the bundle (`databricks bundle deployment bind`) without being recreated, and the robot can own them after a one-time ownership transfer (`ALTER SCHEMA … OWNER TO`, `ALTER VOLUME … OWNER TO`, an admin step in the RUNBOOK).

### The deploy rule

The platform's reusable workflows are the only place the robot's credentials exist. Before deploying, they:
1. run `databricks bundle validate -o json` and check the resolved configuration: no `experimental.scripts`, no `artifacts` build commands, only allowed resource types (jobs, schemas, volumes), catalogs limited to the domain's own, grantees and permission principals limited to the environment's robot, the declared app and the groups listed in the generated permissions;
2. deploy and, in staging, run the mirror job, then the full pipeline, requiring `SUCCESS`;
3. for prod, refuse unless Databricks shows a successful staging pipeline run for this exact commit (the bundle's deployment metadata records the git commit). Only the platform's workflow can query this, so the jobs repo's own run history is no longer trusted.

**Credentials (D6).**
- **Probe P1:** a service principal federation policy with `subject_claim = job_workflow_ref` on Free Edition (account-level API).
- **If it works:** each robot trusts exactly `<platform repo>/.github/workflows/jobs-deploy.yml@refs/tags/platform-v<version>` (staging) or `jobs-release.yml@…` (prod), and the jobs repo's environments hold no Databricks secrets. A platform version bump includes adding the new ref's policy (at most 20 per principal). The AWS role is pinned the same way (probe P2: an AWS condition on the claim, or GitHub's custom subject template).
- **If not:** the secrets and the `staging` and `prod` environments, with the prod reviewer, move to the platform repo. A merge or tag in the jobs repo sends a `repository_dispatch` to the platform repo (through a GitHub App on both repos, or a fine-grained token limited to that), and the platform workflow checks out the jobs repo at that commit, runs the deploy rule and reports a commit status back.
- Engineers get `write` on the jobs repo, never `admin`. CODEOWNERS sends `.github/`, `platform.yml` and `databricks.yml` to the platform team; required once there is a second person.

### Robot rights

- Each robot gets `USE_CATALOG` and `CREATE_SCHEMA` on its own catalog only; `MANAGE` is removed. It owns the schemas and volumes it deploys (existing ones transferred once).
- An owner can grant on its objects to anyone. The deploy rule's grantee check prevents that through deploys; a notebook could still run `GRANT` as the robot. A GOVERNANCE query over `system.access.audit` lists every `updatePermissions` made by a robot outside a deploy run, as the detective control.

### Delivery flow

1. Branch and dev: an engineer deploys their own bundle copy to dev and runs jobs by hand. Dev's schemas and volumes are applied by an admin, as today.
2. Pull request: checks only (lint, tests on fixtures, `validate`, `generate` with no diff, the bundle checks of the deploy rule run offline on `bundle validate` output where possible). No credentials.
3. Merge to `main`: the deploy rule checks and deploys the bundle to staging, runs the mirror, then the full pipeline and the context-graph job, and passes only on `SUCCESS`.
4. Tag `v*` on that commit, approved by the prod reviewer: the deploy rule checks Databricks for that commit's staging success, then deploys to prod. Nothing runs.

### Staging data: the mirror

- A platform job `<project>_landing_mirror`, run as `sp_<project>_mirror` with `READ_VOLUME` on prod's landing volumes and `WRITE_VOLUME` on staging's, copies files present in prod and missing in staging. It never deletes and never writes prod.
- It runs as the first step of each staging run (new files only, so it's cheap after the first time).
- Steps that fetch from outside (the ingest notebooks) must not fetch again in staging; how a job marks and skips them is left to the builder (a `settings.yml` flag that the generator turns into a staging condition is the default).

### Agent context

- `lakehouse-context` runs over stdio on the engineer's laptop with their own CLI login and `--domain` (or `LAKEHOUSE_DOMAIN`). Each repo's MCP config is one command and no URL. Every query runs as the user.
- The staging App, its identity, its permissions and its restart job are removed (a planned delete the plan guard allows once, by address, as in 3.0.0's rename mechanism). `ops.context_calls` keeps its rows; nothing writes it any more. The `--bridge` mode, the HTTP transport and the call recorder are deleted from the wheel.

### Role templates (applied in the UI)

| Can… | Admin | Engineer | Analyst | Viewer |
|---|---|---|---|---|
| Entitlements | all | workspace + SQL | workspace + SQL | SQL only |
| Compute | all | serverless notebooks and jobs in dev; warehouse | serverless notebooks; warehouse; scheduled SQL queries and alerts | warehouse |
| Data in dev | all | all | none | none |
| Data in staging | all | read | none | none |
| Data in prod | all (emergencies) | read; write landing volumes | read marts and `conformed` | read marts' views |
| Jobs | all | own in dev; view in staging and prod | scheduled SQL and alerts only | none |
| GitHub | admin | jobs repo: write | none | none |

GOVERNANCE.md holds this matrix and the UI steps per persona. Groups are `<domain>_<persona>` account groups. Warehouse access for groups is in code (D13); everything else in this table is applied in the UI.

### The grant switch (D8)

In one platform apply and one staging and one prod deploy:
- Terraform forgets `databricks_grants.catalog`, the project stack's `databricks_grants.this` and the scope ACLs for groups with `removed { … lifecycle { destroy = false } }`; nothing is revoked.
- The per-principal grants (`databricks_grant`) for robots, the app and the mirror are added; ones that already exist are no-ops.
- The project stack's schemas and volumes leave Terraform the same way and are bound into the bundle (B2).
- The group grants that exist today stay and are UI-managed from then on; Vitor reviews them once against the role templates.
- The plan guard must show no grant `delete` and no schema, volume or catalog `delete`.

### Rollout order

1. Probes P1, P2, B1, B2, and a mirror dry run in dev (no shared changes). Their results pick the D6 variant and where robot grants live.
2. The paused 3.0.0 work lands on the same branch first, adjusted: no App rename (the App is retired instead), `app_marts` explicit.
3. Platform: `JOBS_ROOTS` reading, robot deed, mirror principal and job, warehouse permissions, grant switch, deploy-rule checks, credentials, App removal, local-only MCP.
4. Jobs repo: generated schema and volume resources, bind and ownership transfer (admin), `platform.yml` keys, workflows, the app moved in.
5. Docs: GOVERNANCE (matrix, audit queries), DESIGN, RUNBOOK, NAMING (Vitor's), DECISIONS rows.

## Acceptance

- No Terraform in the platform repo names a group, except in warehouse and job permission lists (D13); no apply revokes an existing data grant (plans show no grant deletes).
- A schema grant added in the UI survives a staging and a prod deploy (checked by hand once).
- A workflow in the jobs repo that skips the platform's deploy rule cannot obtain Databricks credentials (checked with a throwaway branch workflow).
- A bundle that declares a build script, a resource of another type, another catalog or a grant to a person fails the deploy rule.
- A tag on a commit without a successful staging run is refused by the release, even if the jobs repo's own workflows claim success.
- A robot cannot read or create anything in another environment's catalog (`SHOW GRANTS`).
- The MCP, run by a user without access to a table, cannot describe its data.
- A prod release runs nothing; a staging deploy ends `SUCCESS` on the mirrored inputs.

## Left to the builder

- How ingest steps are marked and skipped in staging (default above).
- The names of internal functions, guard rule ids and workflow jobs.
- The audit query texts.
- How the dispatch fallback reports status (commit status or check run).
- The commit order inside each rollout step.
