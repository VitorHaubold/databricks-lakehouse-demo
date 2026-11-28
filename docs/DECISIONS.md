# Decision log

One row per decision about the stack, data schemas, naming, identities, dependencies or check limits, added in the same commit as the change. Newest last.

| # | Date | Decision | Reason |
|---|---|---|---|
| 1 | 2026-11-28 | Databricks Free Edition as the platform; serverless only. | Free, real Unity Catalog and serverless jobs; its limits are logged in `LIMITATIONS_LOG.md`. |
| 2 | 2026-11-28 | Lakeflow Jobs with PySpark tasks (serverless jobs compute) for ingest, bronze and silver, and SQL tasks (SQL warehouse) for gold. Lakeflow Declarative Pipelines not used. | Shows when to use each compute type; plain PySpark is unit-testable locally; Free Edition allows one active pipeline per type. |
| 3 | 2026-11-28 | Environments `dev`, `staging`, `prod`; catalogs `<env>_supply_chain`; schemas `stockout_radar_<layer>`. | Industry-standard environment names; a domain catalog shared by several repos, each owning a schema prefix. See `NAMING.md`. |
| 4 | 2026-11-28 | Terraform split into `aws/bootstrap`, `aws/main`, `databricks/platform`, `databricks/project` (state per environment) and `databricks/account` (code only, never applied). | Shared catalogs must not be destroyed with one project; Free Edition has no account console. |
| 5 | 2026-11-28 | Terraform state in S3 with native locking (`use_lockfile`), no DynamoDB table. | Terraform ≥ 1.10 supports it; one less resource; about US$0. |
| 6 | 2026-11-28 | Groups and service principals created by Terraform; service principal OAuth secrets created by `scripts/sp_secrets.py`, never by Terraform. | Verified that Free Edition allows workspace-level SCIM and secrets; secrets must never enter Terraform state. |
| 7 | 2026-11-28 | One service principal per deploy environment (`sp_stockout_radar_staging`, `sp_stockout_radar_prod`) plus `sp_stockout_radar_app` for the app. | Least privilege; jobs run as their environment's identity; the app can trigger but not write. |
| 8 | 2026-11-28 | People authenticate with OAuth U2M (CLI profile); machines with OAuth M2M. No personal access tokens unless OAuth login fails. | Short-lived tokens, no long-lived secrets on laptops. |
| 9 | 2026-11-28 | The consumer is a local Next.js app (TypeScript) using `@databricks/sql` and REST, instead of a Databricks AI/BI dashboard. | Shows integration with an external application; dashboards stay a possible addition. |
| 10 | 2026-11-28 | The app runs locally only in v1; ECS Fargate is a README next step. | ECS + load balancer cost about US$25 a month. |
| 11 | 2026-11-28 | Real M5 sales (FOODS_3, 10 stores, top 150 items, 730 days) plus Open-Meteo weather; inventory and purchase orders simulated and labeled. | M5 has no inventory data; honest labeling. |
| 12 | 2026-11-28 | Python 3.12, uv, ruff, import-linter, vulture, deptry, pytest; Node 24+ for the app. | Python version matches Databricks serverless; checks mirror the module rules in `AGENTS.md`. |
| 13 | 2026-11-28 | Repo-local git identity uses the GitHub noreply address. | Keeps personal email out of public history. |
