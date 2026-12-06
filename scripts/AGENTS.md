# scripts

## Purpose
Scripts that run on a laptop (started by Make targets) or in CI: `plan_guard.py`, `bundle_guard.py`, `sp_secrets.py`, `create_catalogs.py` and `deploy_checks.py`. They are not packages: the Python packages never import them. Their tests live in `scripts/tests/`. The job generator is `lakehouse.generate`, not a script.

## Must not
- Commit data or generated files.
- Print secrets or environment variable values.
- Read `.env` directly; values come from the environment the Makefile or caller provides.

## Commands
- `uv run python scripts/plan_guard.py PLAN_JSON --stack bootstrap|aws|shared|domain [--platform-name P] [--jobs-root ROOT]... [--allow-delete ADDRESS]... [--allow-replace ADDRESS]...`: checks `terraform show -json` output: deletes and replaces (`--allow-replace` permits a replace only when its `name` changed), the resource types the stack may manage (an unknown type fails), names, and AWS tags. AWS names derive from the platform name; Databricks names from the `domain` and `project` in each jobs root's `platform.yml`. Run by the `make tf-plan-*` targets; never skip it.
- `uv run python scripts/bundle_guard.py files JOBS_ROOT --domain D`: static allow-list over the jobs repo's `databricks.yml` and its includes, no credentials. Exits 1 with one line per violation. Run by `jobs-ci.yml` and by the `checks` job of `domain-deploy.yml` and `domain-release.yml`.
- `python3 scripts/deploy_checks.py domain-for|check-sha|staging-passed`: standard library only; the workflows' small checks.
- `make sp-secrets` (maintainer only): `sp_secrets.py` creates a 90-day OAuth secret per service principal and writes it to `.env` and to the platform repo's GitHub environments. Secrets go to `gh secret set` on stdin, never argv. Never run it as an agent; tests use a fake CLI runner.
- `make catalogs` (maintainer only, before `make tf-shared`): `create_catalogs.py` creates the twelve layer catalogs with SQL through the Statement API; the shared stack then imports them (Free Edition workaround, see `docs/LIMITATIONS_LOG.md`).
- `uv run pytest scripts/tests -q`: the scripts' tests, and greps over `infra/`.

## Decisions
- Unknown resource types fail the plan guard — a new type forces a deliberate rule instead of slipping through unchecked.
- Secrets go to `gh secret set` on stdin, never argv — argv is visible in process listings and shell history.
- The guard's name rules are per stack and derive from each jobs root's `platform.yml` — a type is allowed only in the stack that manages it, and one guard serves any domain and project.
