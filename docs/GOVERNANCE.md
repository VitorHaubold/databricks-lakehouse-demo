# Governance

Who can change what, what enforces it, and how to check it yourself. Everything runs in one Databricks workspace (Free Edition has one), so the line between environments is drawn by Unity Catalog grants, service principal identities and CI.

Names: `<domain>` and `<project>` come from the jobs repo's `platform.yml`; `<env>` is `dev`, `staging` or `prod`. The sample domain is `sample_retail` with the project `sample_stockout` ([NAMING.md](NAMING.md)).

## The three layers

| Layer | Holds | Changed by | Recorded in |
|---|---|---|---|
| Code | Infrastructure, service principals (robots) and their grants, secret scopes, warehouse and job permission lists | A pull request, applied by Vitor (Terraform) or deployed by the platform's CI (bundles) | git |
| Deploy rule | What a jobs repo may ship, and when | The platform repo's workflows; engineers can't change them | git, GitHub Actions |
| UI | Users, groups, group membership and people's data grants | A workspace admin, in the Databricks UI | `system.access.audit` |

Why the split ([DECISIONS #102](DECISIONS.md)):
- Robots and their rights must be reviewed and repeatable, so they are code.
- People change often, and a company runs this from the UI. The audit log records who did what.
- The provider can only write a whole permission list on a warehouse or a job, so those lists are code, groups included. They are the one place a group appears in Terraform.
- Identity grants are `databricks_grant` (one principal, one object), never `databricks_grants`. A test greps for the second.
- Schemas and volumes are bundle resources with no `grants` key. Measured: bundle grants replace what is there, while a schema with no `grants` key leaves UI grants alone. So a deploy never undoes a grant an admin made.

```mermaid
flowchart LR
  subgraph code["Code (git)"]
    tf["Terraform: robots, robot grants,<br/>scopes, warehouse list"]
    wf["Platform workflows:<br/>domain-deploy, domain-release"]
  end
  subgraph ui["UI (admin)"]
    ppl["Users, groups, membership,<br/>people's data grants"]
  end
  eng["Engineers"] -->|pull request| jobs["Jobs repo"] -->|dispatch| wf
  wf -->|"as sp_&lt;project&gt;_staging / _prod"| ws["Workspace: four catalogs per env"]
  tf --> ws
  ppl --> ws
  ws --> audit[("system.access.audit")]
```

## Identities

| Identity | Kind | Defined in | Used by |
|---|---|---|---|
| `<domain>_engineers`, `<domain>_analysts`, `<domain>_viewers` | Account groups | UI | People |
| `sp_<project>_staging`, `sp_<project>_prod` | Service principals | `infra/databricks/domain` | The platform's deploy and the `run_as` of that environment's jobs |
| `sp_<project>_app` | Service principal | `infra/databricks/domain`, only if `platform.yml` declares an `app` | A consumer app: reads the marts it names |

Grants go to groups and service principals, never to one user ([NAMING.md](NAMING.md)). Robot secrets are made by `scripts/sp_secrets.py`, never by Terraform, so they never reach Terraform state.

## Persona matrix

Four personas. Admins give access in the UI; everything below is a group membership plus the grants in the table.

| | Admin | Engineer | Analyst | Viewer |
|---|---|---|---|---|
| Group | workspace admin | `<domain>_engineers` | `<domain>_analysts` | `<domain>_viewers` |
| Entitlements | all | Workspace access, Databricks SQL access, Consumer access (the default) | the same | Databricks SQL access only |
| Warehouse | manages it | `CAN_USE` (`warehouse_groups` in `platform.yml`) | `CAN_USE` | none |
| `dev_*` catalogs | bypasses | `ALL PRIVILEGES` on `dev_bronze`, `dev_silver`, `dev_gold`, `dev_ops` | none | none |
| `staging_*`, `prod_*` | bypasses | read: `USE CATALOG`, `USE SCHEMA`, `SELECT`, `BROWSE` | none | none |
| Volumes | bypasses | `WRITE_VOLUME` on `dev_bronze` only; staging and prod landing volumes are written by the robots | none | none |
| Marts | bypasses | read (above) | read `prod_gold` | read the marts' views only |
| Jobs | manages | manage own dev jobs; `CAN_VIEW` in staging and prod | none | none |
| Dev secret scope | manages | `WRITE` on `<domain>_dev` | none | none |

How each row is enforced:
- **Entitlements:** a new user gets Workspace access, Databricks SQL access and Consumer access by default. A viewer has the other two removed, so they can open dashboards and shared queries only. Set in Settings, Identity and access, Users, the user's page.
- **Warehouse:** the warehouse's access list is code (`infra/databricks/shared`, from `warehouse_groups`). Analysts can't run anything without it. Viewers get no warehouse of their own: they read through dashboards or a shared query that runs with the owner's rights.
- **Jobs:** `CAN_VIEW` for engineers in staging and prod comes from the job `permissions` in the jobs repo's bundle (authoritative; a deploy resets the list).
- **Catalog and schema grants:** UI or SQL, by an admin, recorded in the audit log.

### Exact grants

An admin can do these in Catalog Explorer (next section) or in the SQL editor. Replace `<domain>`; run as an admin.

Engineers: everything in dev, read in staging and prod, upload to the dev landing volumes.
```sql
GRANT ALL PRIVILEGES ON CATALOG dev_bronze   TO `<domain>_engineers`;
GRANT ALL PRIVILEGES ON CATALOG dev_silver   TO `<domain>_engineers`;
GRANT ALL PRIVILEGES ON CATALOG dev_gold     TO `<domain>_engineers`;
GRANT ALL PRIVILEGES ON CATALOG dev_ops      TO `<domain>_engineers`;
-- Read on staging and prod, repeated for silver, gold and ops and for prod_*:
GRANT USE CATALOG, USE SCHEMA, SELECT, BROWSE ON CATALOG staging_bronze TO `<domain>_engineers`;
GRANT USE CATALOG, USE SCHEMA, SELECT, BROWSE ON CATALOG staging_silver TO `<domain>_engineers`;
GRANT USE CATALOG, USE SCHEMA, SELECT, BROWSE ON CATALOG staging_gold   TO `<domain>_engineers`;
GRANT USE CATALOG, USE SCHEMA, SELECT, BROWSE ON CATALOG staging_ops    TO `<domain>_engineers`;
GRANT USE CATALOG, USE SCHEMA, SELECT, BROWSE ON CATALOG prod_bronze    TO `<domain>_engineers`;
GRANT USE CATALOG, USE SCHEMA, SELECT, BROWSE ON CATALOG prod_silver    TO `<domain>_engineers`;
GRANT USE CATALOG, USE SCHEMA, SELECT, BROWSE ON CATALOG prod_gold      TO `<domain>_engineers`;
GRANT USE CATALOG, USE SCHEMA, SELECT, BROWSE ON CATALOG prod_ops       TO `<domain>_engineers`;
-- WRITE_VOLUME on dev_bronze only (ALL PRIVILEGES already covers it; shown for a narrower setup):
GRANT WRITE VOLUME ON CATALOG dev_bronze TO `<domain>_engineers`;
```

Analysts: read prod's gold layer (the conformed dimensions and the marts).
```sql
GRANT USE CATALOG, USE SCHEMA, SELECT ON CATALOG prod_gold TO `<domain>_analysts`;
```

Viewers: the marts' views only. Per mart schema (`<mart>` is a job name under `prod_gold`):
```sql
GRANT USE CATALOG ON CATALOG prod_gold TO `<domain>_viewers`;
GRANT USE SCHEMA ON SCHEMA prod_gold.<mart> TO `<domain>_viewers`;
GRANT SELECT ON VIEW prod_gold.<mart>.vw_<subject> TO `<domain>_viewers`;
```
A view runs with its owner's rights, so a viewer needs no grant on the tables behind it.

Engineers write their own dev secrets ([the scope](#secrets)):
```bash
databricks secrets put-acl <domain>_dev <domain>_engineers WRITE
```

## UI steps

Validated by hand on 2026-12-05. Needs a workspace admin.

1. **Add a user.** Settings, Identity and access, Users, Add user, then "Add new user to account and workspace". Enter the email and confirm. The user gets the default entitlements.
2. **Put the user in a group.** Settings, Identity and access, Groups, open the group (`<domain>_engineers`, `_analysts` or `_viewers`), the Members tab, Add members. Create a missing group with Add group first: Unity Catalog accepts only account groups, and Free Edition can make them only in the UI ([LIMITATIONS_LOG.md](LIMITATIONS_LOG.md)).
3. **For a viewer,** open the user's page, Entitlements, and turn off Workspace access and Consumer access. Databricks SQL access stays on.
4. **Grant data access.** Catalog, open the catalog or schema, the Permissions tab, Grant, pick the group, tick the privileges from the matrix, Grant. The same as the SQL above.
5. **Check it.** Sign in as the persona's test account and try the actions in "Check it yourself".

## Test accounts

Two real users stand in for the personas: **the test engineer** (in `<domain>_engineers`) and **the test analyst** (in `<domain>_analysts`). Their emails stay out of the repo. Each persona test signs in as one of them.

**Admins bypass the model.** An admin owns the catalogs and can read, write and grant anything, so a persona test never uses an admin: it would pass for the wrong reason. Keep admins out of the engineers group, too.

## `/Workspace/Shared`

- On Free Edition every user can manage it, and that can't be changed: the UI has no Permissions option for it (its owner shows as "System user"), and the API refuses (see LIMITATIONS_LOG). So nothing that matters may live there, and a bundle must never deploy there. On a paid workspace, make it readable by all and writable by admins only.
- Each deploy goes to its robot's own folder (`/Workspace/Users/<robot application id>/.bundle/…`). Only that robot and admins can open it, so nobody else can change the files the job runs.
- The v2 build left a `.bundle` folder in Shared; it was deleted in the v2 teardown (2026-12-06).

## The deploy rule

The jobs repo holds no Databricks secret. It dispatches the platform's workflows ([DECISIONS #98](DECISIONS.md)); engineers can't change those.

| Step | What runs | Rule |
|---|---|---|
| Pull request | The jobs repo's `ci` calls `jobs-ci.yml` | Checks only; no secret, no environment |
| Merge to `main` | `domain-deploy.yml`: job `checks`, then job `staging` | `checks` has no environment and no secret, so it runs before any credential exists: the sha is on `main`, the repo is registered, validate, generate with no diff, and the bundle only holds allowed resources (`scripts/bundle_guard.py files`). `staging` deploys as `sp_<project>_staging` and runs the pipeline; it passes only on `SUCCESS` |
| Tag `v*` | `domain-release.yml`: `checks`, `verify`, `deploy` | `verify` needs a `SUCCESS` staging run of that exact commit, started by the staging robot (`scripts/deploy_checks.py`). `deploy` waits for the `<domain>-prod` reviewer, deploys as `sp_<project>_prod` and runs nothing |

- `bundle deploy` never gets `--auto-approve`. A non-interactive deploy that would destroy something fails (measured, return code 1).
- Roll back by dispatching `domain-release.yml` with an older tag.
- Who can push `v*` tags is the release right: a tag ruleset limits it to repository admins.

## Robot ownership

A robot has `USE_CATALOG` and `CREATE_SCHEMA` on its environment's four catalogs, owns the schemas it creates and has no `MANAGE` ([DECISIONS #105](DECISIONS.md)). It can still grant on what it owns. That isn't prevented; the audit query below detects it. The deploy rule keeps robot code under review, because only reviewed bundles run as a robot.

## Secrets

One secret scope per environment, `<domain>_<env>`, created by `infra/databricks/domain`:

| Scope | Read by | Written by |
|---|---|---|
| `<domain>_dev` | Engineers (dev jobs run as the engineer) | Engineers: `databricks secrets put-acl <domain>_dev <domain>_engineers WRITE` (an admin runs it once) |
| `<domain>_staging` | `sp_<project>_staging` | Workspace admins |
| `<domain>_prod` | `sp_<project>_prod` | Workspace admins |

Terraform creates scopes and who may read them, never a value. Values go in from a scratch notebook ([RUNBOOK.md](RUNBOOK.md), "Set or rotate a source API key"). Engineers never hold production credentials.

## Audit queries

Run as an admin, in the SQL editor. Reading `system.access.audit` needs a grant on the `system` catalog, which admins have.

Grants changed in the last 7 days, and who changed them:
```sql
SELECT event_time, user_identity.email AS actor, action_name,
       request_params['securable_type'] AS securable_type,
       request_params['securable_full_name'] AS securable,
       request_params['changes'] AS changes
FROM system.access.audit
WHERE service_name = 'unityCatalog'
  AND action_name = 'updatePermissions'
  AND event_time >= current_timestamp() - INTERVAL 7 DAYS
ORDER BY event_time DESC;
```

A robot that changed a grant (the ownership case). A service principal's `email` is its application id; replace the two ids with those of `sp_<project>_staging` and `sp_<project>_prod` (`databricks service-principals list`):
```sql
SELECT event_time, user_identity.email AS actor, request_params['securable_full_name'] AS securable,
       request_params['changes'] AS changes
FROM system.access.audit
WHERE service_name = 'unityCatalog'
  AND action_name = 'updatePermissions'
  AND user_identity.email IN ('<staging robot application id>', '<prod robot application id>')
ORDER BY event_time DESC;
```

Group membership and user changes. The action names at account level vary; I have not confirmed them on Free Edition, so list what was recorded before filtering on one:
```sql
SELECT event_time, user_identity.email AS actor, service_name, action_name, request_params
FROM system.access.audit
WHERE service_name = 'accounts'   -- or 'scim'; check with SELECT DISTINCT service_name first
  AND event_time >= current_timestamp() - INTERVAL 7 DAYS
ORDER BY event_time DESC;
```

## What `dq_checks` enforces

The last task of every run fails the run, with one error listing every problem, when:
- a quality rule of the run failed;
- a table differs from the schema the code declares: `schema drift <schema>.<table>: ...`;
- a view a consumer reads lacks a column or type listed in the mart's `contract.json`: `contract <schema>.<table>: ...`.

It runs in every environment, so a hand-made change to a table in staging or prod fails the next run.

## Review

[.github/CODEOWNERS](../.github/CODEOWNERS) names who reviews each area; GitHub uses the last matching line. Every line names Vitor, the only person on the project, and GitHub doesn't let authors approve their own pull requests, so a review isn't required ([DECISIONS #63](DECISIONS.md)). With a team, the owners become GitHub teams and the `main` ruleset requires a code owner's approval. `tests/test_codeowners.py` fails when a platform path loses its line. The jobs repo has its own CODEOWNERS.

## Check it yourself

Run the first group as an admin, the second as the persona's test account.

| Question | How |
|---|---|
| Who has what on a catalog? | `SHOW GRANTS ON CATALOG prod_gold;` in the SQL editor |
| Has someone changed grants by hand? | The first audit query above |
| Have robots drifted from code? | `make tf-plan-domain` and `make tf-plan-shared` (each must say `No changes.`) |
| Who can edit or run the prod job? | `databricks permissions get jobs <job id of <project>_pipeline>` |
| Did the last prod run succeed? | `databricks jobs list-runs --job-id <job id> --limit 1`; `result_state` is `SUCCESS` |

| Persona test | Expected |
|---|---|
| The test engineer creates a table in `dev_silver.<domain>` | Works |
| The test engineer creates a table in `prod_silver` | Refused |
| The test engineer reads `prod_gold` | Works |
| The test engineer uploads a file to a staging landing volume | Refused |
| The test analyst runs `SELECT` on `prod_gold` through the warehouse | Works |
| The test analyst reads `dev_silver` | Refused |
| A grant an admin made on a schema, then a staging deploy | The grant is still there |

## Known limits

- **Admins bypass all of this.** In a company, catalog ownership would belong to a platform group and admin rights would be for emergencies.
- **One workspace.** Free Edition has no account console, so environments can't be bound to separate workspaces. [infra/databricks/account](../infra/databricks/account) holds that setup as code; nobody applies it.
- **"Nobody else can act as a robot" is checked, not enforced.** Who may use a service principal is set by its account rule set, which Terraform doesn't manage here. Read it with the SDK: `w.account_access_control_proxy.get_rule_set(name=f"accounts/{account_id}/servicePrincipals/{application_id}/ruleSets/default", etag="")`, and look for any principal besides the expected manager.
- **No group sync from an identity provider.** Groups are made in the UI. A company would sync them from its identity provider.
- **Bundle grants and job permissions are authoritative** ([LIMITATIONS_LOG.md](LIMITATIONS_LOG.md)). That's why schemas carry no `grants`, and why job permission lists are complete lists in code.

## Found and fixed

| Date | Finding | Fix |
|---|---|---|
| 2026-11-29 | Any workspace user could change what the prod job runs: staging and prod deployed to `/Workspace/Shared/.bundle`, where every user had `CAN_MANAGE`. | Deploy into the robot's own folder ([DECISIONS #57](DECISIONS.md)). |
| 2026-11-29 | The staging gate promoted a run where a task had failed (`SUCCESS_WITH_FAILURES`). | The deploy requires `result_state` `SUCCESS`. |
| 2026-12-05 | Review of the live workspace: analysts couldn't run anything without the warehouse; engineers held `CAN_MANAGE` on it; engineers could upload to staging and prod landing volumes; the App's principals were missing from the authoritative lists; admins sat in the engineers group. | `warehouse_groups` in `platform.yml`; engineers `CAN_USE`; `WRITE_VOLUME` on `dev_bronze` only; the lists are generated for every principal that exists; this matrix and its test accounts. |

## Going public (done 2026-11-30)

The repository became public with secret scanning and push protection on, a `main` ruleset (pull request, CI checks, linear history, no force pushes), a tag ruleset on `refs/tags/v*` (repository admins only), and a required reviewer on the prod environment. The full history, every pull request and the latest Actions logs were scanned for keys, account ids, workspace URLs and emails first.
