# scripts

## Purpose
Repo scripts that run on a laptop, started by Make targets (`generate_synthetic.py`, `plan_guard.py`, `orchestrator.py`, `generate_jobs.py`, `sp_secrets.py` and `create_catalogs.py`). They are not packages: the Python packages never import them. Their tests live in `scripts/tests/`.

## Must not
- Commit data. Generated files stay out of git (tests write them to a temporary folder).
- Print secrets or environment variable values.
- Read `.env` directly. A script gets values from the environment that the Makefile or the caller provides.

## Commands
- `uv run python scripts/generate_synthetic.py --out-dir <dir> [--bad-rows k]`: the files `jobs/m5/01_ingest` writes (`m5/<subdir>`, the weekly feed in `m5/_feed`) on synthetic data (2 stores, 3 items), cut with the `# pure pandas` cells of that notebook (run by the script, so they cannot drift), plus Open-Meteo-shaped weather JSON; for tests and CI.
- `uv run python scripts/plan_guard.py PLAN_JSON [--allow-delete ADDRESS]...`: checks `terraform show -json` output (deletes, resource names, project tags, unknown resource types; schemas must be in `BASE_SCHEMAS` and landing volumes must match the `jobs/*` folders with `landing_volume: true`). Run by the `make tf-*` apply targets and CI before any apply; never skip it.
- `make jobs` (`uv run python scripts/generate_jobs.py`; `make orchestrator` is an alias): writes `resources/jobs/<name>.job.yml` for every `jobs/<name>/` folder (checked first by `lakehouse.validate`; steps `NN_<what>.ipynb|sql` plus `settings.yml`; subfolders and dotfiles are ignored; `_*` folders are not jobs) and also writes `resources/stockout_radar_context.job.yml` (the job `stockout_radar_context`: one wheel task, `context_graph`, no schedule or trigger; the staging deploy runs it after the pipeline) and `resources/stockout_radar_pipeline.job.yml` from the `jobs/` folders (one chain: the `jobs/` folders in `run_after` order, then `dq_checks`); SQL tasks also get the job parameter `as_of_date`, and a job folder may hold a `contract.json`. `scripts/tests/test_orchestrator.py` fails when the committed file is stale and prints the YAML to paste.
- `make sp-secrets [TARGETS=env|github|env,github]` (Vitor only): `scripts/sp_secrets.py` creates a 90-day OAuth secret per service principal and writes it to `.env` (app SP) and GitHub environment secrets (staging, prod). Never run it as an agent; tests use a fake CLI runner.
- `make catalogs` (Vitor only, before `make tf-platform`): `scripts/create_catalogs.py` creates the three `<env>_supply_chain` catalogs with SQL (`CREATE CATALOG IF NOT EXISTS`) through the Statement API; the platform stack then imports them. Free Edition workaround, see `docs/LIMITATIONS_LOG.md`.
- `uv run pytest scripts/tests -q`: the scripts' tests.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Unknown resource types fail the plan guard. | A new resource type forces a deliberate rule in `NAME_RULES` instead of slipping through unchecked. |
| 2026-11-28 | Secrets go to `gh secret set` on stdin, never argv. | argv is visible in process listings and shell history. |
