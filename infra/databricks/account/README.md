# infra/databricks/account

Never applied: Databricks Free Edition has no account console. It shows the multi-workspace setup the platform would use in a company: one metastore per region, one workspace per environment, each catalog bound to its own workspace, a cluster policy for jobs.

CI runs `terraform validate` on it (`make tf-check`); nobody plans or applies it.

## How it maps to this repo

- Here the twelve layer catalogs `<env>_<layer>` (`dev`, `staging`, `prod` × `bronze`, `silver`, `gold`, `ops`) live in one workspace, adopted by `infra/databricks/shared`. In a company each environment gets its own workspace, and `databricks_workspace_binding` makes each environment's four catalogs visible only there.
- The binding needs the catalogs to be `isolation_mode = "ISOLATED"`. The shared stack would set that.
- The domain stacks (`infra/databricks/domain`: service principals, catalog grants, secret scopes) stay the same; only the provider host changes per environment.
- The cluster policy caps job compute. The jobs run on serverless, so it has no effect here.
