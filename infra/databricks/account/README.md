# infra/databricks/account

Never applied: Databricks Free Edition has no account console. It shows the multi-workspace setup the project would use in a company: one metastore per region, one workspace per environment, each catalog bound to its own workspace, a cluster policy for jobs.

CI runs `terraform validate` on it (`make tf-check`); nobody plans or applies it.

## How it maps to this repo

- Here the three catalogs `dev_supply_chain`, `staging_supply_chain` and `prod_supply_chain` live in one workspace, created by `infra/databricks/platform`. In a company each environment gets its own workspace, and `databricks_workspace_binding` makes each catalog visible only there.
- The binding needs the catalogs to be `isolation_mode = "ISOLATED"`. The platform stack would set that.
- Schemas, volumes and grants (`infra/databricks/project`) stay the same; only the provider host changes per environment.
- The cluster policy caps job compute. This repo's jobs run on serverless, so it has no effect here.
