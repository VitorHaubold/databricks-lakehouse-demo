# scripts

## Purpose
Repo scripts that run on a laptop, started by Make targets (`plan_guard.py`, `bundle_guard.py`, `sp_secrets.py` and `create_catalogs.py`) and, in CI, `deploy_checks.py`. The job generator is `lakehouse.generate` (`lakehouse-generate`, run in the jobs repo), not a script. They are not packages: the Python packages never import them. Their tests live in `scripts/tests/`.

## Must not
- Commit data. Generated files stay out of git (tests write them to a temporary folder).
- Print secrets or environment variable values.
- Read `.env` directly. A script gets values from the environment that the Makefile or the caller provides.

## Commands
- `uv run python scripts/plan_guard.py PLAN_JSON --stack bootstrap|aws|shared|domain [--platform-name P] [--jobs-root ROOT]... [--allow-delete ADDRESS]... [--allow-replace ADDRESS]...`: checks `terraform show -json` output: deletes and replaces (`--allow-replace` permits a replace of that address only when its `name` changed), resource types the stack may manage, names, and the AWS tags. AWS names derive from the platform name (default `TF_VAR_platform_name`); Databricks names from the `domain` and `project` of each `--jobs-root`'s `platform.yml`, read by `lakehouse.generate.read_settings` (one root for `domain`, any number for `shared`): catalogs `<env>_<layer>`, principals `sp_<project>_*`, scopes `<domain>_<env>`, secret ACLs on staging and prod scopes only, grants on a layer catalog or one of its schemas and never to a group, and warehouse access lists with domain groups and service principals only. Run by the `make tf-*` targets before any apply; never skip it.
- `make sp-secrets [TARGETS=env|github|env,github]` (Vitor only): `scripts/sp_secrets.py` creates a 90-day OAuth secret per service principal `sp_<project>_*` (`make sp-secrets` passes `--jobs-root`, whose `platform.yml` gives domain and project) and writes it to `.env` (app SP) and to the platform repo's GitHub environments `<domain>-staging` and `<domain>-prod` (`REPO=` or `TF_VAR_github_repository` names the repo). Never run it as an agent; tests use a fake CLI runner.
- `make catalogs` (Vitor only, before `make tf-shared`): `scripts/create_catalogs.py` creates the twelve layer catalogs `<env>_<layer>` (`dev`, `staging`, `prod` × `bronze`, `silver`, `gold`, `ops`) with SQL (`CREATE CATALOG IF NOT EXISTS`) through the Statement API; the shared stack then imports them. Free Edition workaround, see `docs/LIMITATIONS_LOG.md`.
- `uv run python scripts/bundle_guard.py files JOBS_ROOT --domain D`: static allow-list over the jobs repo's `databricks.yml` and its includes, no credentials (top-level and target keys, resource types, no `grants`, `run_as` of staging and prod, group permissions at `CAN_VIEW`, job permission overrides only). Exits 1 with one line per violation. Run by `jobs-ci.yml` and by the `checks` job of `domain-deploy.yml` and `domain-release.yml` (no environment, no secret) before any `bundle validate`.
- `python3 scripts/deploy_checks.py domain-for|check-sha|staging-passed`: standard library only; the workflows' small checks (the registered domain from `DOMAIN_REPOS`, a 40-hex sha, a staging pipeline run that ended exactly `SUCCESS` for the commit and was started by the staging robot).
- `uv run pytest scripts/tests -q`: the scripts' tests, and greps over `infra/` (`test_infra_stacks.py`).

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Unknown resource types fail the plan guard. | A new resource type forces a deliberate rule in `NAME_RULES` instead of slipping through unchecked. |
| 2026-11-28 | Secrets go to `gh secret set` on stdin, never argv. | argv is visible in process listings and shell history. |
| 2026-12-04 | `NAME_RULES` became `name_rules(domain, project)` and every pattern derives from the two settings (DECISIONS #93). | One guard for any domain and project. |
| 2026-12-05 | `name_rules(stack, platform_name, domains, projects)`: rules per stack (`bootstrap`, `aws`, `shared`, `domain`), the domain and project read from each jobs root's `platform.yml`; the App, restart job, schema, volume, group and OIDC rules are gone (DECISIONS #97). | A type is allowed only in the stack that manages it; the settings live in one file per domain. |
