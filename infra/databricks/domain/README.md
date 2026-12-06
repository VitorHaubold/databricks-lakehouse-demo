# infra/databricks/domain

One domain's identities, in one state per domain (`databricks/domains/<domain>.tfstate`). The domain and project come from `<JOBS_ROOT>/platform.yml`. A platform admin applies it with `make tf-domain JOBS_ROOT=<jobs repo>`; `make tf-plan-domain` plans it and runs the plan guard.

- The service principals `sp_<project>_staging` and `sp_<project>_prod` (the robots the staging and prod jobs run as) and, if `app` is declared, `sp_<project>_app`.
- Each robot: `USE_CATALOG` and `CREATE_SCHEMA` on its environment's four catalogs, as `databricks_grant` (one principal per resource, so other grants stay).
- The app, if declared: `USE_CATALOG` on `prod_gold` and `prod_ops`; `USE_SCHEMA` and `SELECT` on `prod_gold.<mart>` for each `app.marts` entry and on `prod_ops.<domain>` (the prod bundle deploy must have created them).
- The secret scopes `<domain>_dev`, `_staging` and `_prod`, with each robot's `READ` on its own scope. The dev scope has no ACL here: engineers get `WRITE` with `databricks secrets put-acl <domain>_dev <domain>_engineers WRITE` (docs/GOVERNANCE.md). No secret value is ever in Terraform.

No group anywhere in this stack.
