# infra

## Purpose
Terraform stacks, each a folder with its own state and lock file. The maintainer applies every one from a laptop; CI runs no Terraform.
- `aws/bootstrap` (local state): the state bucket `lakehouse-platform-tfstate-<account id>`.
- `aws/main`: the US$1 budget and its SNS topic. AWS names are `<slug>-*` and tagged `Project=<slug>`, where the slug is `TF_VAR_platform_name` with `_` replaced by `-`.
- `databricks/shared`: the twelve layer catalogs `<env>_<bronze|silver|gold|ops>` (imported; `make catalogs` creates them with SQL first) and the starter warehouse (imported) with its authoritative access list, built from every jobs root's `platform.yml` (`var.jobs_roots`). It looks each domain's service principals up by name, so plan it after every domain stack is applied.
- `databricks/domain` (one state per domain, `var.jobs_root`): the service principals `sp_<project>_staging` and `_prod`, their `USE_CATALOG` and `CREATE_SCHEMA` on their environment's four catalogs, and the secret scopes `<domain>_<env>` with each principal's `READ`.
- `databricks/account`: code only, never planned or applied.

Catalog names are built in each stack's `locals` (Terraform can't call `lakehouse.config`); both follow `docs/NAMING.md`.

## Must not
- Run `terraform apply`, `destroy`, `import` or any `terraform state` command. Agents run `fmt`, `validate` and `plan` only.
- Put secrets in Terraform: no secret resources, variables or outputs.
- Create, read or change anything outside the `lakehouse-platform-` prefix; the AWS account hosts other projects.
- Put a group in a stack, except the warehouse access list of `databricks/shared`. Identity grants are `databricks_grant` (one principal, one securable), never `databricks_grants` (a test greps for it).
- Spell a domain or project name in a `.tf` file: they come from `platform.yml`.
- Put credentials, profiles or regions in provider blocks; they come from `AWS_PROFILE` and `AWS_REGION`.

## Commands
- Plan targets run `scripts/plan_guard.py --stack <stack>` after the plan; `GUARD_ARGS=` passes `--allow-replace ADDRESS` (only for a replace that changes `name`) and `--allow-delete ADDRESS`.
- `make tf-check`: `fmt -check`, `init -backend=false` and `validate` for every stack.
- `make tf-plan-bootstrap` needs `AWS_PROFILE`, `AWS_REGION`, `TF_VAR_github_repository`, `TF_VAR_platform_name`; `make tf-plan-aws` also `TF_STATE_BUCKET` and `TF_VAR_alert_email`.
- `make tf-plan-domain [JOBS_ROOT=<jobs repo>]` needs `AWS_PROFILE`, `AWS_REGION`, `TF_STATE_BUCKET`, `DATABRICKS_CONFIG_PROFILE`; the state key comes from the domain in `<JOBS_ROOT>/platform.yml`.
- `make tf-plan-shared [JOBS_ROOTS=<root>,<root>]` also needs `DATABRICKS_WAREHOUSE_ID`; `JOBS_ROOTS` is comma-separated, no spaces in a path.
- `make tf-bootstrap|aws|domain|shared` and `make catalogs` apply (or create): maintainer only.

## Decisions
- Each stack commits its `.terraform.lock.hcl` with hashes for linux_amd64, darwin_arm64 and darwin_amd64 — CI and laptops install the same provider build.
- The state bucket allows TLS only and expires noncurrent versions after 30 days — hardening without cost; old state versions do not pile up.
- CI runs no Terraform and holds no AWS role — only a person applies, so nothing in CI can change infrastructure.
- Layer catalogs live in `databricks/shared`, and a domain stack only adds principals, grants and scopes — catalogs are shared by every domain.
