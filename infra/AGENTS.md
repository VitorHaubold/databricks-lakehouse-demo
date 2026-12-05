# infra

## Purpose
Terraform stacks, each a folder with its own state and lock file. Vitor applies every one from a laptop; CI runs no Terraform.
- `aws/bootstrap` (local state): the state bucket `lakehouse-platform-tfstate-<account id>`.
- `aws/main` (`aws/main.tfstate`): the US$1 budget and its SNS topic. AWS names are `<slug>-*` and tagged `Project=<slug>`, where the slug is `TF_VAR_platform_name` with `_` → `-` (`lakehouse-platform`).
- `databricks/shared` (`databricks/shared.tfstate`): the twelve layer catalogs `<env>_<bronze|silver|gold|ops>` (imported; `make catalogs` creates them with SQL first) and the starter warehouse (imported) with its authoritative access list, built from every jobs root's `platform.yml` (`var.jobs_roots`): per domain the staging and prod robots and the app (if `app` is declared) `CAN_USE`, the `warehouse_groups` as `<domain>_<key>`, and `var.extra_warehouse_principals`. It looks the robots up by name, so plan it after every domain stack is applied.
- `databricks/domain` (`databricks/domains/<domain>.tfstate`, one state per domain; `var.jobs_root`): the principals `sp_<project>_staging`, `_prod` (and `_app` if `app` is declared), each robot's `USE_CATALOG` and `CREATE_SCHEMA` on its environment's four catalogs, the app's read grants in prod, and the scopes `<domain>_<env>` with each robot's `READ` (no ACL on the dev scope). No group anywhere.
- `databricks/account`: code only, never planned or applied.

Catalog names are built in each stack's `locals` (Terraform can't call `lakehouse.config`); both follow `docs/NAMING.md`.

## Must not
- Run `terraform apply`, `destroy`, `import` or any `terraform state` command. Agents run `fmt`, `validate` and `plan` only; Vitor applies.
- Put secrets in Terraform: no secret resources, no secret variables, no outputs that contain secrets.
- Create, read or change anything outside the `lakehouse-platform-` prefix. The AWS account hosts other projects.
- Put a group in a stack, except the warehouse access list of `databricks/shared`. Identity grants are `databricks_grant` (one principal, one securable), never `resource "databricks_grants"` (a test greps for it).
- Spell a domain or project name in a `.tf` file: they come from `platform.yml` (a test greps for `sample_` and `stockout`).
- Put credentials, profiles or regions in provider blocks. They come from `AWS_PROFILE` and `AWS_REGION`.

## Commands
- Plan targets run `scripts/plan_guard.py --stack <stack>` after the plan; `GUARD_ARGS=` passes extra guard options: `--allow-replace ADDRESS` (only a replace that changes `name`) and `--allow-delete ADDRESS`.
- `make tf-check`: `fmt -check`, `init -backend=false` and `validate` for every stack. Agents may run it.
- `make tf-plan-bootstrap`: plan for `aws/bootstrap` (needs `AWS_PROFILE`, `AWS_REGION`, `TF_VAR_github_repository`, `TF_VAR_platform_name`).
- `make tf-plan-aws`: the same for `aws/main` (also `TF_STATE_BUCKET`, `TF_VAR_alert_email`).
- `make tf-plan-domain [JOBS_ROOT=<jobs repo>]`: plan for `databricks/domain` (needs `AWS_PROFILE`, `AWS_REGION`, `TF_STATE_BUCKET`, `DATABRICKS_CONFIG_PROFILE`); the state key comes from the domain in `<JOBS_ROOT>/platform.yml` (default `../databricks-lakehouse-demo-jobs`).
- `make tf-plan-shared [JOBS_ROOTS=<root>,<root>]`: plan for `databricks/shared` (also `DATABRICKS_WAREHOUSE_ID`; `TF_VAR_extra_warehouse_principals` optional). `JOBS_ROOTS` is comma-separated, no spaces in a path; default `JOBS_ROOT`. Plan it after every domain stack is applied.
- `make tf-bootstrap`, `make tf-aws`, `make tf-domain`, `make tf-shared`, `make catalogs`: plan, guard, then apply (or create). Vitor only.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Each stack commits its `.terraform.lock.hcl` with hashes for linux_amd64, darwin_arm64 and darwin_amd64 (DECISIONS #30). | CI and Macs install the same provider build. |
| 2026-11-28 | The state bucket allows TLS only and expires noncurrent versions after 30 days (DECISIONS #31). | Hardening without cost; old state versions do not pile up. |
| 2026-11-28 | The GitHub role can only read state and manage `*.tflock` objects (DECISIONS #32). | CI plans; it never applies AWS changes. Superseded 2026-12-05: the role is gone (DECISIONS #97). |
| 2026-12-05 | Four stacks for platform v3: `aws/bootstrap`, `aws/main` (no GitHub OIDC provider or role), `databricks/shared` and `databricks/domain` (one state per domain); `databricks/platform` and `databricks/project` are deleted (DECISIONS #97). | Layer catalogs are shared by every domain; a domain only adds principals, grants and scopes; CI runs no Terraform. |
