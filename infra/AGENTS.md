# infra

## Purpose
Terraform stacks for AWS (`aws/bootstrap`, `aws/main`) and `databricks/platform`, `databricks/project` (one state per environment) and `databricks/account` (code only, never planned or applied). Each stack is a folder with its own state and lock file. DESIGN §6 lists what each stack manages and who applies it.

## Must not
- Run `terraform apply`, `destroy`, `import` or any `terraform state` command. Agents run `fmt`, `validate` and `plan` only; Vitor applies.
- Put secrets in Terraform: no secret resources, no secret variables, no outputs that contain secrets.
- Create, read or change anything outside the `<project>-` prefix (for example `fuel-tracker-`). The AWS account hosts other projects.
- Put credentials, profiles or regions in provider blocks. They come from `AWS_PROFILE` and `AWS_REGION`.

## Commands
- Every plan target needs `TF_VAR_domain` and `TF_VAR_project` (the guard checks names against them); `GUARD_ARGS=` passes extra guard options: `--allow-replace ADDRESS` (only a replace that changes `name`) and `--allow-delete ADDRESS`. The one use so far is the 3.0.0 context App rename in staging: `GUARD_ARGS="--allow-replace 'databricks_app.context[0]' --allow-delete 'databricks_grant.context_app_catalog[0]' --allow-delete 'databricks_permissions.context_app[0]'"`. The project stack reads `marts` from `<JOBS_ROOT>/platform.yml`.
- `make tf-check`: `fmt -check`, `init -backend=false` and `validate` for every stack.
- `make tf-plan-bootstrap`: plan for `aws/bootstrap`, then `scripts/plan_guard.py`. Agents may run it.
- `make tf-plan-aws`: the same for `aws/main` (needs `TF_STATE_BUCKET` and `TF_VAR_alert_email`).
- `make tf-plan-platform`: plan for `databricks/platform` (needs `TF_STATE_BUCKET`, `DATABRICKS_CONFIG_PROFILE`, `DATABRICKS_WAREHOUSE_ID`). Agents may run it.
- `make tf-plan-project ENV=dev|staging|prod`: plan for `databricks/project` (needs `TF_STATE_BUCKET`, `DATABRICKS_CONFIG_PROFILE`; the platform stack must be applied first). Agents may run it.
- `make tf-bootstrap`, `make tf-aws`, `make tf-platform`, `make tf-project ENV=dev`: plan, guard, then apply. Vitor only. Staging and prod project stacks are applied by CI (`deploy.yml`, `release.yml`), after the same plan guard.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Each stack commits its `.terraform.lock.hcl` with hashes for linux_amd64, darwin_arm64 and darwin_amd64 (DECISIONS #30). | CI and Macs install the same provider build. |
| 2026-11-28 | The state bucket allows TLS only and expires noncurrent versions after 30 days (DECISIONS #31). | Hardening without cost; old state versions do not pile up. |
| 2026-11-28 | The GitHub role can only read state and manage `*.tflock` objects (DECISIONS #32). | CI plans; it never applies AWS changes. |
