# A generic platform repo: design

Status: draft for Vitor's approval (2026-12-04). Decisions taken with Vitor the same day.

## Intent

The platform repo (`databricks-lakehouse-demo`) should read as a general data platform: infrastructure, governance, documentation, compute and the agent context (MCP) setup. Today it reads as built for one market segment: "stockout", "supply_chain", M5 and Kaggle appear in about 80 of its files. The domain belongs in the jobs repo, which is the domain.

## Decisions (Vitor, 2026-12-04)

1. **Names:** the wheel becomes `lakehouse-platform`. The commands become `lakehouse-context`, `lakehouse-generate` and `lakehouse-task` (were `stockout-context`, `stockout-generate`, `stockout-radar-task`).
2. **Infra names come from settings, values kept.** The platform code and Terraform hold no domain names. Two settings drive them:
   - `domain` (`supply_chain`) gives catalogs `<env>_<domain>`, groups `<domain>_engineers` and `<domain>_analysts`, and secret scopes `<domain>_<env>`;
   - `project` (`stockout_radar`) gives service principals `sp_<project>_<env|app>`, AWS names `<project with hyphens>-*` and the `Project` tag, job names `<project>_pipeline` and `<project>_context`, and the restart job.

   This deployment keeps today's values, so no catalog, group, scope, principal, AWS resource or job is recreated.
3. **The Next.js app moves to the jobs repo,** next to the mart and the contract it reads.
4. **The repo names stay** (`databricks-lakehouse-demo`, `databricks-lakehouse-demo-jobs`).

## Where the settings live

- **The jobs repo's `platform.yml`** gains `domain: supply_chain` and `project: stockout_radar`, plus `marts: [stockout_risk]`, which replaces the hard-coded mart schema in `infra/databricks/project/schemas.tf`.
  - The reusable workflows pass the settings to Terraform (`-var`), to the bundle and to the App's `app.yaml`.
  - The generator reads them for job names and the wheel URL.
- **Vitor's `.env`** (laptop applies of the bootstrap, AWS and platform stacks) gains `TF_VAR_domain` and `TF_VAR_project`. They are names, not secrets, so they go in `.env.example` and the README table.
- **Wheel tasks** already take `--catalog`. `catalog_for(env)` gains a `domain` argument, and nothing reads a default.
- **The MCP server** takes `--domain` (or `LAKEHOUSE_DOMAIN`). The jobs repo's MCP configs and the App's `app.yaml` set it.

## The one thing that is recreated

The App is renamed from `mcp-stockout-context` to `mcp-<project with hyphens>-context` (`mcp-stockout-radar-context`). Terraform replaces it once:
- a new App service principal, whose grants Terraform recreates in the same apply;
- a new URL, which the jobs repo's MCP configs get in the same bump.

The plan guard allows this one replace explicitly, by name, for that deploy only. The old call log rows stay in `ops.context_calls`.

## Release

Platform `3.0.0`, a breaking release because of the command and package names. The jobs repo bumps to it in one PR:
- `platform.yml`, the workflow refs, the MCP configs and `pyproject.toml`;
- regenerated `resources/`: only the wheel URL, `package_name` and `entry_point` change, and the job names stay;
- the app moved in, with a `frontend` job in its `ci.yml` and in its ruleset.

The platform's `frontend` CI job and required check go away.

## Acceptance

- `git grep -iE "stockout|supply_chain|kaggle|\bm5\b|walmart|open_meteo"` in the platform repo finds only `docs/DECISIONS.md` history rows, `docs/superpowers/` and test fixtures, each named in a list in the PR.
- The plans for the bootstrap, AWS, platform and project stacks (dev, staging, prod) show `No changes`, apart from the App replace in staging.
- The jobs repo deploys staging (`SUCCESS`, App `RUNNING`, a bridge smoke test through the new URL) and releases prod with the same row counts.
- The app runs from the jobs repo (`npm run check`, then `npm run dev` against prod).

## Rollback

Every step is a PR. The jobs repo pins the platform, so reverting its bump PR returns it to 2.1.0, which still exists as a release. Going back recreates the App under its old name. Nothing in Databricks or AWS changes name, so there is no data step to undo.

## Left to the builder

- The README of each repo: the platform's becomes a general platform guide; the Stockout Radar story, the data table and the app section move to the jobs repo's README.
- Generic examples in the docs and the MCP tool texts (for example "a job such as `fuel_prices`" instead of `m5`).
