# Databricks lakehouse platform

[![CI](https://github.com/VitorHaubold/databricks-lakehouse-demo/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/VitorHaubold/databricks-lakehouse-demo/actions/workflows/ci.yml?query=branch%3Amain)

A general Databricks lakehouse platform, built entirely as code: Terraform, Databricks Asset Bundles and GitHub Actions. It has no domain of its own; two settings, `domain` and `project`, name everything.
A data engineer adds a job by writing PySpark and SQL in a numbered folder. The platform generates the job, enforces the rules, deploys it through staging and releases it to prod.
[databricks-lakehouse-demo-jobs](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs) is the sample domain (`sample_retail`), a retail stockout pipeline that deploys through this platform to staging and prod.

## Architecture

Two repositories. This one is the platform: the `lakehouse-platform` wheel, the Terraform stacks and the deploy workflows. A jobs repo is a domain: its jobs, its bundle and a `platform.yml` that pins a platform release. The jobs repo holds no Databricks secret; it asks the platform to deploy.
`lakehouse-context` is a local MCP server that gives an editor's assistant the job rules and the table graph.

```mermaid
flowchart LR
  subgraph JOBS["Jobs repo (a domain)"]
    J["jobs/&lt;name&gt;/ steps + settings.yml<br/>platform.yml, databricks.yml"]
  end
  subgraph PLAT["Platform repo (this one)"]
    W["lakehouse-platform wheel<br/>generate, validate, quality, runtime"]
    D["domain-deploy.yml<br/>domain-release.yml"]
    TF["Terraform: aws/bootstrap, aws/main,<br/>databricks/shared, databricks/domain"]
  end
  subgraph UC["Unity Catalog: 12 layer catalogs"]
    B["&lt;env&gt;_bronze<br/>source job schemas"] --> S["&lt;env&gt;_silver<br/>domain schema"] --> G["&lt;env&gt;_gold<br/>domain + mart schemas"]
    O["&lt;env&gt;_ops<br/>runs, quality, quarantine"]
  end
  J -->|pins a release| W
  J -->|merge or tag dispatches| D
  D -->|"bundle deploy as the environment's robot"| UC
  TF -->|catalogs, robots, grants, scopes| UC
```

`<env>` is dev, staging or prod.

![Staging pipeline run](docs/images/pipeline-run.png)

One orchestrator job per domain runs every source, conformed and mart job in order and ends with `dq_checks`, a final task that fails the run on a broken quality rule, schema drift against the `CREATE` statements in code, or a broken consumer contract. The design, with its trade-offs, is in [docs/DESIGN.md](docs/DESIGN.md).

## Governance

- **Code holds infrastructure.** Terraform defines the catalogs, the warehouse list, the robots (`sp_<project>_staging`, `_prod`), their grants and the secret scopes. A plan guard refuses deletes, replaces and off-pattern names.
- **The UI holds people.** Admins manage users, groups and their data grants in the Databricks UI; `system.access.audit` records it. Terraform never manages a group or a person's grant.
- **The deploy rule lives in this repo.** The jobs repo dispatches `domain-deploy` and `domain-release` here, where the credentials are. Engineers can't change the rule, and the domain repo holds no Databricks secret.
- **Four personas.** Admin; engineer (all privileges in dev, read in staging and prod); analyst (read `prod_gold`); viewer (a mart's views). Admins can read everything, so access is tested with two non-admin users.
- **Drift is detected, then decided.** `terraform plan -refresh-only` shows a hand edit; the fix is to write it in code or let the apply revert it ([drift exercise](docs/RUNBOOK.md#drift-exercise)). `dq_checks` catches drift in tables.

![Layer catalogs](docs/images/catalogs.png)

The matrix, exact grants, audit queries and checks: [docs/GOVERNANCE.md](docs/GOVERNANCE.md).

## CI/CD

1. **Pull request.** The jobs repo's CI validates the job folders, checks the generated files are current and checks the bundle against an allow-list. No secret is involved.
2. **Merge.** The platform deploys staging as the staging robot and runs the whole pipeline, tagged with the commit. It passes only if the run ends exactly `SUCCESS`.
3. **Tag `v*`.** The platform checks that staging passed for that exact commit, waits for the prod reviewer, and deploys that commit to prod. A prod deploy runs nothing.

![Staging deploy: static checks, then deploy and a full run](docs/images/staging-deploy.png)

![Prod release with approval](docs/images/release-approval.png)

This repo's own CI runs lint, import rules, unit and local Spark tests, gitleaks, `terraform validate` and actionlint. Terraform is never applied by CI. Steps and rollback: [docs/RUNBOOK.md](docs/RUNBOOK.md).

## Repo layout

| Path | What it holds |
|---|---|
| `lakehouse/` | The `lakehouse-platform` wheel, one folder per module: `config`, `quality`, `validate`, `runtime`, `generate`, `context`, `tasks` |
| `infra/` | Terraform stacks: `aws/bootstrap`, `aws/main`, `databricks/shared`, `databricks/domain`, `databricks/account` (never applied) |
| `.github/workflows/` | `ci.yml`, `platform-release.yml`, the reusable `jobs-ci.yml`, and `domain-deploy.yml` and `domain-release.yml` |
| `scripts/` | Laptop scripts: `plan_guard.py`, `create_catalogs.py`, `sp_secrets.py`, and the deploy checks |
| `docs/` | Design, naming, decisions, runbook, governance and the guide for adding a job |

## Bootstrapping

You need Python 3.12 with uv, Terraform 1.10 or later, the Databricks CLI, AWS CLI v2, gitleaks, `gh` and `jq`, plus a Databricks Free Edition workspace, an AWS account and a GitHub account. Versions and install commands: [docs/RUNBOOK.md](docs/RUNBOOK.md#requirements).

To build the platform from an empty workspace and AWS account, with both repos cloned side by side and `.env` filled in:

1. `make setup && make check`, then `set -a; source .env; set +a`.
2. `make tf-bootstrap` creates the state bucket. Put its name in `.env` as `TF_STATE_BUCKET`.
3. `make tf-aws` creates the budget alert.
4. Create the three account groups `<domain>_engineers`, `_analysts` and `_viewers` in the workspace UI.
5. `make catalogs` creates the twelve layer catalogs.
6. `make tf-domain` creates the robots, their grants and the secret scopes.
7. `make tf-shared` adopts the catalogs and sets the warehouse access list.
8. Register the domain in GitHub, tag a platform release, then merge in the jobs repo to deploy staging and tag `v*` to release prod.

Every apply target plans and runs the plan guard first. The complete steps, with the commands for step 8, are in [docs/RUNBOOK.md](docs/RUNBOOK.md#build-from-scratch).

## Constraints and cost

- **Databricks Free Edition:** serverless only, one small SQL warehouse, at most 5 concurrent job tasks, a daily compute quota, no account console and no workload identity federation. The design follows these limits, and each one found is logged with its error text and workaround in [docs/LIMITATIONS_LOG.md](docs/LIMITATIONS_LOG.md).
- **AWS costs about US$0 to US$1 a month:** an S3 bucket for Terraform state and a US$1 budget with an SNS email. Nothing is billed by the hour. Teardown: [docs/RUNBOOK.md](docs/RUNBOOK.md#cost-and-teardown).
- **Batch only,** one workspace. A second domain adds a jobs repo and one Terraform stack, not catalogs.

## Docs

- [docs/DESIGN.md](docs/DESIGN.md): layout, job contract, governance model, infrastructure, CI/CD and trade-offs
- [docs/GOVERNANCE.md](docs/GOVERNANCE.md): who can change what, how it is enforced, how to check it
- [docs/RUNBOOK.md](docs/RUNBOOK.md): requirements, environment variables, build from scratch, release, drift, secrets, teardown
- [docs/ADDING_A_JOB.md](docs/ADDING_A_JOB.md): writing a job, with a real example
- [docs/NAMING.md](docs/NAMING.md): catalog, schema, table and identity names
- [docs/DECISIONS.md](docs/DECISIONS.md): the decisions that hold today
- [docs/LIMITATIONS_LOG.md](docs/LIMITATIONS_LOG.md): Free Edition limits and workarounds
- [AGENTS.md](AGENTS.md): module map, commands and conventions for contributors

## License

MIT for the code. A domain's data is not included and is subject to its sources' terms.
