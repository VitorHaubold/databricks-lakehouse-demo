# scripts

## Purpose
Repo scripts that run on a laptop, started by Make targets (`plan_guard.py`, `bundle_guard.py`, `sp_secrets.py` and `create_catalogs.py`). The job generator is `lakehouse.generate` (`lakehouse-generate`, run in the jobs repo), not a script. They are not packages: the Python packages never import them. Their tests live in `scripts/tests/`.

## Must not
- Commit data. Generated files stay out of git (tests write them to a temporary folder).
- Print secrets or environment variable values.
- Read `.env` directly. A script gets values from the environment that the Makefile or the caller provides.

## Commands
- `uv run python scripts/plan_guard.py PLAN_JSON --domain D --project P [--allow-delete ADDRESS]... [--allow-replace ADDRESS]...`: checks `terraform show -json` output (deletes, resource names derived from the domain and project settings, which default to `TF_VAR_domain` and `TF_VAR_project`, project tags, unknown resource types; `--allow-replace` permits a replace of that address only when its `name` changed; an in-place update of the OIDC provider is allowed when only its tags change; schemas must be the base schemas or a mart in the jobs repo's `platform.yml`, and landing volumes must match the `jobs/*` folders with `landing_volume: true` under `--repo-root`, which is the jobs repo: `make tf-plan-project` passes it from `JOBS_ROOT`). Run by the `make tf-*` apply targets and CI before any apply; never skip it.
- `make sp-secrets [TARGETS=env|github|env,github]` (Vitor only): `scripts/sp_secrets.py` creates a 90-day OAuth secret per service principal `sp_<project>_*` (`--project`, default `TF_VAR_project`) and writes it to `.env` (app SP) and GitHub environment secrets (staging, prod). Never run it as an agent; tests use a fake CLI runner.
- `make catalogs` (Vitor only, before `make tf-platform`): `scripts/create_catalogs.py` creates the three `<env>_<domain>` catalogs (`--domain`, default `TF_VAR_domain`) with SQL (`CREATE CATALOG IF NOT EXISTS`) through the Statement API; the platform stack then imports them. Free Edition workaround, see `docs/LIMITATIONS_LOG.md`.
- `uv run python scripts/bundle_guard.py files JOBS_ROOT --domain D`: static allow-list over the jobs repo's `databricks.yml` and its includes, no credentials (top-level and target keys, resource types, no `grants`, `run_as` of staging and prod, group permissions at `CAN_VIEW`, job permission overrides only). Exits 1 with one line per violation. Run by the deploy workflow before any `bundle validate`.
- `uv run pytest scripts/tests -q`: the scripts' tests.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Unknown resource types fail the plan guard. | A new resource type forces a deliberate rule in `NAME_RULES` instead of slipping through unchecked. |
| 2026-11-28 | Secrets go to `gh secret set` on stdin, never argv. | argv is visible in process listings and shell history. |
| 2026-12-04 | `NAME_RULES` became `name_rules(domain, project)` and every pattern derives from the two settings (DECISIONS #93). | One guard for any domain and project. |
| 2026-12-02 | `NAME_RULES` gains `databricks_app` (`mcp-stockout-context`), `databricks_job` (`stockout_radar_context_app_restart`) and `databricks_grant`, each pinned to one name; a replace of either is still refused (DECISIONS #90). | The project stack now creates the context App and its restart job in staging; any other App or job in a plan is a mistake. |
