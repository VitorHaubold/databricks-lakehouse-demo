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
| 14 | 2026-11-28 | The job runs `ingest_weather` after `silver_sales_daily`, not first. | Weather is fetched up to the latest loaded sales date, which exists only after silver sales load. |
| 15 | 2026-11-28 | Weather windows are up to 366 days; one run loops until it catches up (at most 3 calls per city). | A 90-day window per run would need 9 runs to load 730 days. |
| 16 | 2026-11-28 | `sp_stockout_radar_staging` and `sp_stockout_radar_prod` get CAN_USE on the warehouse. | Their jobs run as the SP, and the gold SQL tasks run on the warehouse. |
| 17 | 2026-11-28 | `dq_checks` asserts gold row counts (rows at the latest as-of = series in silver); `deploy.yml` checks the run result. | No extra script; the same check protects every environment. |
| 18 | 2026-11-28 | Table comments live in the DDL; Unity Catalog tags live in `sql/gold/99_tags.sql`, the last gold task. | `SET TAGS` works only on Databricks, so local Spark tests skip file 99. |
| 19 | 2026-11-28 | `make teardown` destroys the three project stacks and `aws/main`; for the platform stack and the state bucket it prints manual steps. | Catalogs have `prevent_destroy` and other repos may share them. |
| 20 | 2026-11-28 | `.env.example` sets `STOCKOUT_RADAR_ENV=prod`. | The app SP has grants only in prod, so `dev` would fail on the first query. |
| 21 | 2026-11-28 | Bronze lands CSV columns as strings. | Bad values reach silver and quarantine instead of failing the stream; quarantine counts become testable. |
| 22 | 2026-11-28 | The bundle finds the warehouse with a variable lookup by name ("Serverless Starter Warehouse"). | Dev deploys need no warehouse ID; CI takes the ID from a secret. |
| 23 | 2026-11-28 | Failure emails go to the bundle variable `notification_email` (`TF_VAR_alert_email` locally, secret `ALERT_EMAIL` in CI). | In staging and prod the deployer is an SP with no mailbox, and the email must not be committed. |
| 24 | 2026-11-28 | Implementation plan for M0–M9 lives in `docs/superpowers/plans/`. | Plans travel with the repo; same place as the orchestrator repo. |
| 25 | 2026-11-28 | Python dev tools: pytest, ruff, import-linter, vulture, deptry (dev group); runtime packages are added in the milestone that first uses them. | Fast checks from day one; deptry stays quiet because nothing is declared before it is imported. |
| 26 | 2026-11-28 | Initial check limits: ruff line length 100, rules E,F,W,I,B,UP,SIM,C90,PL,RUF, complexity 10, max 6 args, 12 branches, 50 statements; files at most 300 lines (`*.py *.ts *.tsx *.sql *.tf`); vulture min confidence 80; deptry ignores DEP004 for Databricks-provided packages (`pyspark`, `delta_spark`, `databricks.sdk`) once they are declared. | Strict enough to keep modules small and readable; relaxing any of them later needs Vitor's OK. |
| 27 | 2026-11-28 | GitHub Actions are pinned by commit SHA; gitleaks runs as a pinned, checksum-verified binary. | A moved tag cannot change what CI runs, and the binary avoids the license key the gitleaks action needs for organizations. |
| 28 | 2026-11-28 | Runtime packages pandas>=2.1 and numpy>=1.26 (simulation; floors match what Databricks serverless ships, so the wheel forces no upgrade). | The simulation core is a pure pandas function run through `applyInPandas`; numpy gives seeded, order-stable random draws. |
| 29 | 2026-11-28 | The Kaggle CLI runs through `uvx --with six kaggle==2.2.5`; it is not a project dependency. | Version 2.2.5 omits its `six` dependency, and only `make data` needs the CLI. |
| 30 | 2026-11-28 | AWS provider `hashicorp/aws ~> 6.0` (locked at 6.74.0), lock files committed with hashes for linux_amd64, darwin_arm64 and darwin_amd64. | Current major version; CI (Linux) and Macs install the same build. |
| 31 | 2026-11-28 | The state bucket denies requests without TLS and expires noncurrent versions after 30 days (and aborts incomplete uploads after 7). | Hardening at no cost; old state versions do not pile up. |
| 32 | 2026-11-28 | The GitHub OIDC role trusts only pull requests, `main` and the `staging` and `prod` environments, and can only read state and manage `*.tflock` objects. | CI plans and never applies AWS changes; a fork or feature branch cannot assume the role. |
| 33 | 2026-11-28 | The US$1 budget is filtered on the `Project=stockout-radar` cost allocation tag. | The account hosts other projects; their cost must not trigger this alert. The tag must be activated in Billing. |
