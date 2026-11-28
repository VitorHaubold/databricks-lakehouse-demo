# Limitations log

Databricks Free Edition (and other platform) limits found while building, with the workaround. Add a row when you hit one; include the exact error text.

| Date | Area | Finding | Workaround |
|---|---|---|---|
| 2026-11-28 | Workspace | One workspace and one pre-provisioned metastore; no account console or account APIs. | Environments are catalogs in one workspace; account-level Terraform kept as code only (`infra/databricks/account`). |
| 2026-11-28 | Catalogs | `CREATE CATALOG` works. `DROP CATALOG` fails with `CATALOG_NOT_EMPTY` because every new catalog gets a `default` schema. | Use `DROP CATALOG … CASCADE` (Terraform: `force_destroy` only on non-shared catalogs). |
| 2026-11-28 | Networking | Outbound internet is restricted to trusted domains; `https://archive-api.open-meteo.com` returned HTTP 200 from serverless. | None needed for Open-Meteo. |
| 2026-11-28 | Identity | Workspace-level groups and service principals can be created through the SCIM API; `service-principal-secrets-proxy create` issues OAuth secrets; client-credentials tokens work against workspace APIs. | None needed. |
| 2026-11-28 | CLI login | `databricks auth login` failed with `state mismatch` when an older login tab redirected to `localhost:8020`, and fell back to `login.databricks.com` when `--host` was empty. | Pass `--host` explicitly; run with `BROWSER=echo` and open the URL in a private window. |
| 2026-11-28 | Compute | Serverless only; one 2X-Small SQL warehouse; at most 5 concurrent job tasks; daily fair-use quota (compute stops for the day when exceeded). | Small data; job graph never exceeds 5 parallel tasks; the app caches results and doesn't poll queries. |
| 2026-11-28 | System tables | The `system` catalog exposes `access`, `billing`, `compute`, `lakeflow`, `query`, `storage` and other schemas. Read access not yet tested. | Test in M7; fall back to `stockout_radar_ops.pipeline_runs`. |
